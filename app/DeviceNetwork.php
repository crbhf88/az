<?php
namespace App;

use App\Models\Device;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Str;

final class DeviceNetwork {
    public static function binding($id) {
        return DB::table('device_proxy_bindings')->where('device_id',$id);
    }

    public static function view(?object $b): array {
        if (!$b) return ['status'=>'direct','route'=>''];
        $values=(array)$b;
        unset($values['lease'],$values['version']);
        $values['route']=$b->pool_id?'pool:'.$b->pool_id:'proxy:'.$b->proxy_id;
        return $values;
    }

    public static function log(int $user,string $message,?string $device=null,?int $proxy=null): void {
        DB::table('proxy_logs')->insert(['user_id'=>$user,'message'=>$message,'device_id'=>$device,'proxy_id'=>$proxy]);
    }

    public static function selection(int $user, ?string $route): array {
        if (!$route) return [];
        abort_unless(preg_match('/^(pool|proxy):([1-9][0-9]{0,17})$/D',$route,$m),422,'无效线路');
        $pool=$m[1]==='pool';
        abort_unless(DB::table($pool?'proxy_pools':'proxies')->where('user_id',$user)->where('id',$m[2])->exists(),404);
        return ['pool_id'=>$pool?$m[2]:null,'proxy_id'=>$pool?null:$m[2]];
    }

    public static function bind(Device $d, array $selection, bool $new=false): void {
        $query=self::binding($d->id);
        $old=$query->first();
        if (!$old && !$selection) return;
        if ($old && $selection && $old->pool_id==$selection['pool_id'] && $old->proxy_id==$selection['proxy_id']) return;
        if (!$new && $selection) {
            // Isolate first. A failed attempt never reports that a direct device is protected.
            Agent::call('bind',$d,['isolated'=>true]);
        }
        DB::transaction(function () use($query,$selection,$d) {
            $query->delete();
            if ($selection) DB::table('device_proxy_bindings')->insert(['device_id'=>$d->id]+$selection);
            self::log($d->user_id,$selection?'已绑定，等待网关检测':'已明确解除代理绑定',$d->id);
        });
        if (!$selection) Agent::call('bind',$d,['isolated'=>false]);
    }

    public static function update(Device $d, array $fields): void {
        self::binding($d->id)->update($fields);
    }

    public static function stopped(Device $d): void {
        self::update($d,['status'=>'stopped','next_check'=>PHP_INT_MAX,'exit_ip'=>null,'latency'=>null,'message'=>null]);
    }

    public static function refresh(Device $d, bool $force=false): void {
        $b=self::binding($d->id)->first();
        if (!$b) return;
        try {
            $result=Agent::call('network-check',$d);
            if ($result['status']==='stopped') {
                self::stopped($d);
                return;
            }
            if ($result['status']==='direct') {
                Agent::call('bind',$d,['isolated'=>true]);
                $result=['status'=>'blocked'];
            }
            if (!$b->version && in_array($result['status'],['ready','failed'],true)) {
                // Previously edited credentials or a removed pool member must not stay active.
                Agent::call('network-apply',$d,['version'=>Str::random(20)]);
                $result=['status'=>'blocked'];
            }
            $healthy=$result['status']==='ready' && $b->version && ($result['version']??null)===$b->version;
            $scheduled=$b->rotate_at && $b->rotate_at<=time();
            $renew=$b->renew_at && $b->renew_at<=time();
            $expired=$b->expires && $b->expires<=time();
            $failures=$healthy?0:$b->failures+1;
            if (!$force && !$scheduled && !$renew && !$expired && $healthy) {
                self::success($d,$b,$result);
                return;
            }
            if (!$force && !$scheduled && !$renew && !$expired && $result['status']==='failed' && $failures<3 && $b->version) {
                self::failure($d,$b,'线路检测失败，禁止直连，等待重试');
                return;
            }
            $ids=$b->pool_id?DB::table('proxy_pool_members')->where('pool_id',$b->pool_id)->orderBy('id')->pluck('proxy_id')->all():[$b->proxy_id];
            $pos=array_search($b->current_id,$ids);
            $failover=!$healthy && ($b->failures>=3 || ($result['status']==='failed' && $failures>=3));
            $rotate=$force || $scheduled || $renew || $expired || $failover;
            if ($pos===false) $pos=0;
            elseif ($force || $scheduled || $failover) $pos=($pos+1)%count($ids);
            $candidate=DB::table('proxies')->where('user_id',$d->user_id)->find($ids[$pos]);
            if ($candidate->id != $b->current_id) {
                // Track failed acquisitions too, otherwise a dead first entry pins the entire pool.
                if ($b->version) Agent::call('network-apply',$d,['version'=>Str::random(20)]);
                $attempt=['current_id'=>$candidate->id,'version'=>null,'lease'=>null,'rotate_at'=>0,
                    'expires'=>0,'renew_at'=>0,'failures'=>0,'exit_ip'=>null,'latency'=>null,'status'=>'pending'];
                self::update($d,$attempt);
                $b=(object)array_replace((array)$b,$attempt);
                self::log($d->user_id,'选择线路 '.$candidate->name,$d->id,$candidate->id);
            }
            $reuse=!$rotate && $b->lease && $candidate->id==$b->current_id;
            [$ep,$expires]=$reuse?[ProxySource::read($b->lease),$b->expires]:ProxySource::acquire($candidate,$d->id);
            $version=Str::random(20);
            $interval=$b->pool_id?(int)DB::table('proxy_pools')->where('id',$b->pool_id)->value('interval_minutes'):0;
            Agent::call('network-apply',$d,['endpoint'=>$ep,'version'=>$version,'expires'=>$expires]);
            $fields=['current_id'=>$candidate->id,'lease'=>ProxySource::seal($ep),'expires'=>$expires,
                'renew_at'=>$expires?$expires-min(60,max(1,intdiv($expires-time(),2))):0,
                'rotate_at'=>$interval?time()+60*$interval:0,'version'=>$version,'status'=>'pending',
                'failures'=>0,'next_check'=>time()+10,'exit_ip'=>null,'latency'=>null,'message'=>null];
            self::update($d,$fields);
            $b=(object)array_replace((array)$b,$fields);
            self::log($d->user_id,'已应用线路 '.$candidate->name,$d->id,$candidate->id);
            $result=Agent::call('network-check',$d);
            if ($result['status']==='ready' && $result['version']===$version) self::success($d,$b,$result);
            else self::failure($d,$b,'出口检测失败，已禁止直连');
        } catch (\Throwable $e) {
            self::failure($d,$b,$e instanceof \Symfony\Component\HttpKernel\Exception\HttpException ? $e->getMessage() : '代理提取或切换失败，请检查服务商和授权');
        }
    }

    private static function next($b, int $seconds): int {
        $next=time()+$seconds;
        foreach ([$b->renew_at,$b->rotate_at,$b->expires] as $due) if ($due>time()) $next=min($next,$due);
        return $next;
    }

    private static function success(Device $d,$b,$result): void {
        $v=['exit_ip'=>$result['exit_ip'],'latency'=>$result['latency'],'status'=>'ready'];
        self::update($d,$v+['failures'=>0,'message'=>null,'checked_at'=>time(),'next_check'=>self::next($b,60)]);
        DB::table('proxies')->where('id',$b->current_id)->update($v+['last_error'=>null]);
        if ($b->status!=='ready' || $b->exit_ip!==$v['exit_ip'])
            self::log($d->user_id,'出口已验证 '.$v['exit_ip'],$d->id,$b->current_id);
    }

    private static function failure(Device $d,$b,string $msg): void {
        $v=['status'=>'failed','exit_ip'=>null,'latency'=>null];
        self::update($d,$v+['failures'=>$b->failures+1,'message'=>$msg,'checked_at'=>time(),'next_check'=>self::next($b,60)]);
        if ($b->current_id) DB::table('proxies')->where('id',$b->current_id)->update($v+['last_error'=>$msg]);
        if ($b->status!=='failed' || $b->failures===2) self::log($d->user_id,$msg,$d->id,$b->current_id);
        if ($b->failures===2 && !$b->version && $b->pool_id) self::update($d,['next_check'=>time()]);
    }
}
