<?php
namespace App;

use App\Models\{Device,User};
use Illuminate\Support\Facades\DB;
use Symfony\Component\HttpKernel\Exception\HttpException;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Cache;
use Illuminate\Validation\Rule;

final class DeviceController {
    private function values(Request $r, ?Device $device = null): array {
        $unique = Rule::unique('devices')->where('user_id', $device?->user_id ?? $r->user()->id);
        if ($device) $unique->ignore($device);
        return $r->validate([
            'directory_id'=>['sometimes','integer','min:1'],
            'name' => ['required','string','max:48',$unique],
            'resolution' => ['required',Rule::in(['540x960','720x1280','1080x1920'])],
        ], ['name.unique'=>'该设备名称已存在','name.required'=>'请输入设备名称',
            'name.max'=>'名称不能超过 48 个字符','resolution.in'=>'不支持此分辨率']);
    }

    public function index(Request $r) {
        $user=$r->user();
        $devices=Access::devices($user)->with('owner:id,name,role')->latest()->get();
        $states=[];
        // Agent requests are limited to 100 devices, including the administrator's view.
        foreach(array_chunk($devices->pluck('id')->all(),100) ?: [[]] as $chunk) {
            $info=Agent::call('list',null,['ids'=>$chunk]);
            $states+=$info['states'];
        }
        unset($info['states']);
        $bindings=DB::table('device_proxy_bindings')->whereIn('device_id',$devices->pluck('id'))->get()->keyBy('device_id');
        return ['devices'=>$devices->map(fn($d)=>$d->toArray()+$states[$d->id]+[
            'mine'=>$d->user_id===$user->id, 'network'=>DeviceNetwork::view($bindings->get($d->id))]),
            'host'=>$info,'directories'=>Access::directories($user)->get(),'max_running'=>$user->isAdmin()?null:$user->max_running];
    }

    private function hasCapacity(User $owner, ?string $current=null): bool {
        if ($owner->isAdmin()) return true;
        $ids=$owner->devices()->pluck('id')->all();
        $states=Agent::call('list',null,['ids'=>$ids])['states'];
        $running=fn($s)=>in_array($s['state'],['running','booting'],true);
        if ($current && isset($states[$current]) && $running($states[$current])) return true;
        return count(array_filter($states,$running)) < $owner->max_running;
    }

    public function create(Request $r) {
        $owner=$r->user();
        return $this->locked('user-'.$owner->id,function() use($r,$owner) {
            abort_if($owner->devices()->count()>=100,409,'设备数量已达上限');
            $r->validate(['route'=>'nullable|string|max:40','auto_start'=>'sometimes|boolean']);
            $values=$this->values($r);
            $selection=DeviceNetwork::selection($owner->id,$r->input('route'));
            $auto=$r->boolean('auto_start',true);
            $start=$auto && $this->hasCapacity($owner);
            $device=DB::transaction(function() use($owner,$values,$selection) {
                $values['directory_id']=Access::destination($owner,$values['directory_id']??null);
                $d=$owner->devices()->create($values);
                DeviceNetwork::bind($d,$selection,true);
                if ($selection) DeviceNetwork::stopped($d);
                Access::log($owner,'创建设备',$d->name.' · '.$d->id);
                return $d;
            });
            try {
                $result=$start ? Agent::call('create',$device,['isolated'=>!!$selection]) :
                    ['running'=>false,'reason'=>$auto?'已达该账号的运行配额':''];
                if ($selection && $result['running']) DeviceNetwork::update($device,['status'=>'pending','next_check'=>0]);
            } catch (HttpException $e) {
                Access::log($owner,'启动设备',$device->id,'失败');
                abort($e->getStatusCode(), '设备已保存，启动失败。'.$e->getMessage());
            }
            return response()->json($device->toArray()+['started'=>$result['running'],'reason'=>$result['reason']??''],201);
        });
    }

    private function locked(string $id, callable $fn) {
        $lock = Cache::lock('desk-'.$id, 60);
        abort_unless($lock->get(), 409, '操作进行中，请稍后重试');
        try {
            return $fn();
        } finally {
            $lock->release();
        }
    }

    public function change(Request $r, string $id, ?string $action=null, bool $batch=false) {
        $actor=$r->user();
        return $this->locked($id,function() use($actor,$r,$id,$action,$batch) {
            $device=Access::devices($actor)->findOrFail($id);
            $options=['isolated'=>DeviceNetwork::binding($id)->exists()];
            $target=$device->name.' · '.$id;
            $label=($batch?'批量':'').(['start'=>'开机','stop'=>'关机','restart'=>'重启','enable-camera'=>'启用相机'][$action]
                ?? ($r->isMethod('delete')?'删除设备':'编辑设备'));
            try {
                if ($r->isMethod('delete')) {
                    Agent::call('delete',$device);
                    $device->delete();
                } elseif ($r->isMethod('patch')) {
                    $values=$this->values($r,$device);
                    $move=isset($values['directory_id']) && (int)$values['directory_id']!==$device->directory_id;
                    abort_if($move && !$actor->isAdmin(),403,'仅管理员可移动设备');
                    if ($move) $label='移动设备 '.$device->directory_id.' → '.$values['directory_id'];
                    DB::transaction(function() use($device,$values,$options,$move) {
                        if ($move) Access::destination($device->owner,$values['directory_id']);
                        $device->fill($values);
                        if ($device->isDirty('resolution')) Agent::call('resize',$device,$options);
                        $device->save();
                    });
                } else {
                    if (in_array($action,['start','restart'],true)) {
                        $this->locked('user-'.$device->user_id,function() use($device,$action,$options) {
                            abort_unless($this->hasCapacity($device->owner,$device->id),409,'已达该账号的运行配额，请先关机或调整配额');
                            Agent::call($action,$device,$options);
                        });
                    } else Agent::call($action,$device,$options);
                    if ($action==='stop') DeviceNetwork::stopped($device);
                    else DeviceNetwork::update($device,['status'=>'pending','next_check'=>0]);
                }
            } catch (\Throwable $e) {
                Access::log($actor,$label,$target,'失败');
                throw $e;
            }
            Access::log($actor,$label,$target);
            return ['ok'=>true];
        });
    }

    public function batch(Request $r) {
        $v=$r->validate(['action'=>'required|in:start,stop,restart','ids'=>'required|array|min:1|max:100','ids.*'=>'uuid|distinct']);
        $results=[];
        foreach($v['ids'] as $id) {
            try {
                $results[]=['id'=>$id]+$this->change($r,$id,$v['action'],true);
            } catch (HttpException $e) {
                $results[]=['id'=>$id,'ok'=>false,'message'=>$e->getMessage()];
            } catch (\Illuminate\Database\Eloquent\ModelNotFoundException $e) {
                $results[]=['id'=>$id,'ok'=>false,'message'=>'设备不可用或无权访问'];
            } catch (\Throwable $e) {
                report($e);
                $results[]=['id'=>$id,'ok'=>false,'message'=>'操作失败，请检查设备状态'];
            }
        }
        return ['results'=>$results];
    }

    public function input(Request $r, string $id) {
        $device = Access::devices($r->user())->findOrFail($id);
        if ($device->user_id!==$r->user()->id && Cache::add('desk-control-'.$r->user()->id.'-'.$id,1,60))
            Access::log($r->user(),'远程操作',$id);
        return Agent::call('input', $device, $r->only('key','x','y','endX','endY','duration','text'));
    }

    public function gmail(Request $r, string $id, string $operation) {
        $user=$r->user();
        $device=Access::devices($user)->findOrFail($id);
        $result=Agent::call('gmail-'.$operation,$device);
        Access::log($user,$operation==='install'?'请求安装 Gmail':'打开 Gmail',$device->name.' · '.$id);
        return response()->json($result,$operation==='install'?202:200);
    }

    public function camera(Request $r, string $id, string $operation) {
        $device = Access::devices($r->user())->findOrFail($id);
        abort_unless($r->isSecure() || in_array($r->ip(), ['127.0.0.1','::1'], true), 403, '请使用 HTTPS 或本机地址开启摄像头');
        $args = [];
        if ($operation !== 'start') {
            $token = $r->header('X-Camera-Token', '');
            abort_unless(preg_match('/^[a-f0-9]{48}$/D', $token), 422, '相机会话无效');
            $args['token'] = $token;
        }
        if ($operation === 'frame') {
            abort_unless($r->header('Content-Type') === 'image/jpeg', 415, '仅支持 JPEG');
            $frame = $r->getContent();
            abort_if(strlen($frame) > 262144, 413, '画面过大');
            $args['image'] = base64_encode($frame);
        }
        $result=Agent::call('camera-'.$operation, $device, $args);
        if ($operation!=='frame') Access::log($r->user(),$operation==='start'?'共享摄像头':'停止共享',$id);
        return response()->json($result)
            ->header('Cache-Control','no-store');
    }

    public function stream(Request $r, string $id) {
        $device = Access::devices($r->user())->findOrFail($id);
        $mode=$r->query('preview')==='1'?'preview':'stream';
        return response('', 200, ['X-Accel-Redirect'=>'/_desk/'.$mode.'/'.$device->id, 'Cache-Control'=>'no-store']);
    }
}
