<?php
namespace App;

use App\Models\Device;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Cache;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\Rule;

final class ProxyController {
    private function user(): int { return request()->user()->id; }
    private function owned(string $table) { return DB::table($table)->where('user_id',$this->user()); }
    private function get(string $table,int $id) {
        $record=$this->owned($table)->find($id);
        abort_unless($record,404);
        return $record;
    }
    private function unique(string $table,?int $id) {
        return ['required','string','max:64',Rule::unique($table)->where('user_id',$this->user())->ignore($id)];
    }
    public function index() {
        $proxies=$this->owned('proxies')->orderByDesc('id')->get();
        $bindings=DB::table('device_proxy_bindings as b')->join('devices as d','d.id','=','b.device_id')
            ->where('d.user_id',$this->user())->get(['b.proxy_id','b.pool_id','b.current_id','d.name','b.expires']);
        foreach ($proxies as $p) {
            $cfg=ProxySource::read($p->config);
            unset($p->config,$p->user_id);
            $p->host=$cfg['host']??null;
            $p->port=$cfg['port']??null;
            $p->udp=$cfg['udp']??false;
            $p->auth=!empty($cfg['username']);
            $p->devices=$bindings->filter(fn($b)=>$b->proxy_id==$p->id || $b->current_id==$p->id)->values();
        }
        $pools=$this->owned('proxy_pools')->get();
        $members=DB::table('proxy_pool_members')->whereIn('pool_id',$pools->pluck('id'))->orderBy('id')->get();
        foreach ($pools as $pool) {
            $pool->members=$members->where('pool_id',$pool->id)->pluck('proxy_id')->values();
            $pool->devices=$bindings->where('pool_id',$pool->id)->pluck('name')->values();
        }
        return ['proxies'=>$proxies,'pools'=>$pools,'logs'=>$this->owned('proxy_logs')->latest('id')->limit(100)->get()];
    }

    private function insert(string $name,string $kind,array $cfg,?int $provider=null): int {
        return DB::table('proxies')->insertGetId(['user_id'=>$this->user(),'name'=>$name,'kind'=>$kind,
            'provider_id'=>$provider,'protocol'=>$cfg['protocol'],'config'=>ProxySource::seal($cfg),
            'created_at'=>now(),'updated_at'=>now()]);
    }

    public function save(Request $r,?int $id=null) {
        $old=$id?$this->get('proxies',$id):null;
        $v=$r->validate(['name'=>$this->unique('proxies',$id),'kind'=>'required|in:static,gateway,api',
            'protocol'=>'required|in:http,socks5','username'=>'nullable|string|max:255','password'=>'nullable|string|max:255',
            'udp'=>'sometimes|boolean','provider'=>'nullable|array','clear_auth'=>'sometimes|boolean']);
        $oldCfg=$old?ProxySource::read($old->config):[];
        abort_if($old && $old->kind!==$v['kind'],422,'请新建不同类型的线路');
        $cfg=['protocol'=>$v['protocol'],'udp'=>$v['protocol']==='socks5' && $r->boolean('udp')];
        foreach (['username','password'] as $k)
            $cfg[$k]=$r->boolean('clear_auth')?'':($v[$k]??$oldCfg[$k]??'');
        $provider=$old->provider_id??null;
        if ($v['kind']!=='api') $cfg=ProxySource::endpoint($cfg+$r->only('host','port'));
        return DB::transaction(function () use($id,$old,$v,$cfg,$provider){
            if ($v['kind']==='api' && (!$provider || !empty($v['provider']['url']))) {
                $data=['user_id'=>$this->user(),'config'=>ProxySource::seal(ProxySource::provider($v['provider']??[]))];
                if ($provider) $this->owned('proxy_providers')->where('id',$provider)->update($data);
                else $provider=DB::table('proxy_providers')->insertGetId($data);
            }
            if (!$old) $id=$this->insert($v['name'],$v['kind'],$cfg,$provider);
            else {
                $this->owned('proxies')->where('id',$id)->update(['name'=>$v['name'],'protocol'=>$cfg['protocol'],
                    'config'=>ProxySource::seal($cfg),'updated_at'=>now(),'status'=>'pending','exit_ip'=>null,'latency'=>null,'last_error'=>null]);
                DB::table('device_proxy_bindings')->where('current_id',$id)->update(['lease'=>null,'version'=>null,
                    'next_check'=>0,'status'=>'pending','failures'=>0,'expires'=>0,'renew_at'=>0]);
            }
            return ['id'=>$id];
        });
    }

    public function batch(Request $r) {
        $data=$r->validate(['lines'=>'required|string|max:65536','protocol'=>'required|in:http,socks5',
            'format'=>['sometimes',Rule::in(ProxySource::FORMATS)]]);
        $input=preg_replace('/^\xEF\xBB\xBF/','',$data['lines']);
        $lines=array_filter(array_map('trim',preg_split('/\R/u',$input)),'strlen');
        abort_if(!$lines || count($lines)>200,422,'一次可导入 1 到 200 条');
        $batch=bin2hex(random_bytes(3));
        return DB::transaction(function () use($lines,$batch,$data) {
            foreach ($lines as $i=>$line) {
                try { $cfg=ProxySource::parse($line,$data['protocol'],$data['format']??'auto'); }
                catch (\Symfony\Component\HttpKernel\Exception\HttpException $e) {
                    abort(422,'第 '.($i+1).' 行：'.$e->getMessage().'，未导入');
                } catch (\Illuminate\Validation\ValidationException) {
                    abort(422,'第 '.($i+1).' 行的地址、端口、协议或账号密码无效，未导入');
                }
                $this->insert('导入-'.$batch.'-'.($i+1),'static',$cfg);
            }
            return ['count'=>count($lines)];
        });
    }

    public function remove(int $id) {
        $p=$this->get('proxies',$id);
        abort_if(DB::table('proxy_pool_members')->where('proxy_id',$id)->exists() ||
            DB::table('device_proxy_bindings')->where('proxy_id',$id)->orWhere('current_id',$id)->exists(),
            409,'请先解除设备和代理池关联');
        $this->owned('proxies')->where('id',$id)->delete();
        if ($p->provider_id) $this->owned('proxy_providers')->where('id',$p->provider_id)->delete();
        return ['ok'=>true];
    }

    public function test(int $id) {
        $p=$this->get('proxies',$id);
        try {
            [$endpoint,$expiry]=ProxySource::acquire($p);
            $result=Agent::call('proxy-test',null,['endpoint'=>$endpoint]);
        } catch (\Throwable $e) {
            $msg = $e instanceof \Symfony\Component\HttpKernel\Exception\HttpException
                ? $e->getMessage() : '提取数据格式错误或检测服务异常，请检查配置';
            $this->owned('proxies')->where('id',$id)->update(['status'=>'failed','exit_ip'=>null,'latency'=>null,'last_error'=>$msg]);
            DeviceNetwork::log($this->user(),$p->name.' · '.$msg,null,$id);
            abort(422,$msg);
        }
        $this->owned('proxies')->where('id',$id)->update(['exit_ip'=>$result['exit_ip'],'latency'=>$result['latency'],'status'=>'ready','last_error'=>null]);
        DeviceNetwork::log($this->user(),$p->name.' 检测通过 '.$result['exit_ip'],null,$id);
        return $result+['expires'=>$expiry];
    }

    public function fetch(int $id) {
        $this->get('proxy_providers',$id);
        $pid=$this->owned('proxies')->where('provider_id',$id)->value('id');
        abort_unless($pid,404);
        return $this->test($pid);
    }

    public function pool(Request $r,?int $id=null) {
        if ($id) $this->get('proxy_pools',$id);
        $v=$r->validate(['name'=>$this->unique('proxy_pools',$id),'interval_minutes'=>'required|integer|between:0,43200',
            'members'=>'required|array|min:1|max:200','members.*'=>'required|integer|distinct']);
        abort_unless($this->owned('proxies')->whereIn('id',$v['members'])->count()===count($v['members']),422,'无效的池成员');
        return DB::transaction(function () use($id,$v) {
            $row=['user_id'=>$this->user(),'name'=>$v['name'],'interval_minutes'=>$v['interval_minutes']];
            if (!$id) $id=DB::table('proxy_pools')->insertGetId($row);
            else {
                $this->owned('proxy_pools')->where('id',$id)->update($row);
                DB::table('proxy_pool_members')->where('pool_id',$id)->delete();
                $bindings=DB::table('device_proxy_bindings')->where('pool_id',$id);
                $bindings->update(['rotate_at'=>$v['interval_minutes']?time()+60*$v['interval_minutes']:0]);
                $bindings->whereNotIn('current_id',$v['members'])->update(['current_id'=>null,'lease'=>null,'version'=>null,
                    'status'=>'pending','next_check'=>0,'expires'=>0,'renew_at'=>0]);
            }
            foreach ($v['members'] as $proxy) DB::table('proxy_pool_members')->insert(['pool_id'=>$id,'proxy_id'=>$proxy]);
            return ['id'=>$id];
        });
    }

    public function removePool(int $id) {
        $this->get('proxy_pools',$id);
        abort_if(DB::table('device_proxy_bindings')->where('pool_id',$id)->exists(),409,'请先解除设备关联');
        $this->owned('proxy_pools')->where('id',$id)->delete();
        return ['ok'=>true];
    }

    public function network(Request $r,string $id) {
        $d=Access::devices($r->user())->findOrFail($id);
        abort_if($r->isMethod('put') && $d->user_id!==$r->user()->id,403,'仅设备所有者可更改代理绑定');
        if (!$r->isMethod('get')) {
            $lock=Cache::lock('desk-'.$id,90);
            abort_unless($lock->get(),409,'线路正在操作中，请稍后重试');
            try {
                if ($r->isMethod('put')) {
                    $data=$r->validate(['route'=>'present|nullable|string|max:40']);
                    DeviceNetwork::bind($d,DeviceNetwork::selection($d->user_id,$data['route']));
                } else {
                    abort_unless(DeviceNetwork::binding($id)->exists(),409,'设备未绑定线路');
                    DeviceNetwork::refresh($d,$r->is('*/rotate'));
                }
            } finally { $lock->release(); }
        }
        return DeviceNetwork::view(DeviceNetwork::binding($id)->first());
    }
}
