<?php
namespace App;
use App\Models\User;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\{DB,Hash};
use Illuminate\Validation\Rule;

final class AdminController {
    public function resources(Request $r) {
        abort_unless($r->user()->isAdmin(),403,'需要管理员权限');
        return Agent::call('resource-get');
    }

    public function saveResources(Request $r) {
        abort_unless($r->user()->isAdmin(),403,'需要管理员权限');
        $values=$r->validate([
            'max_running'=>'required|integer|between:1,100',
            'cpus'=>'required|integer|min:1',
            'memory_mib'=>'required|integer|min:1024',
            'min_available_mib'=>'required|integer|min:512',
        ],['*.integer'=>'资源设置必须为整数','*.required'=>'请填写全部资源设置',
           '*.min'=>'资源设置不能小于 :min','max_running.between'=>'同时运行上限应为 1 至 100 台']);
        $limits=array_map('intval',$values);
        $result=Agent::call('resource-set',null,['limits'=>$limits]);
        Access::log($r->user(),'修改主机资源',sprintf('同时运行 %d 台 · 单台 %d 核 / %d MiB · 开机门槛 %d MiB',
            $limits['max_running'],$limits['cpus'],$limits['memory_mib'],$limits['min_available_mib']));
        return $result;
    }

    public function users() {
        return ['users'=>User::withCount('devices')->orderBy('id')->get()];
    }

    public function logs() {
        return ['logs'=>DB::table('operation_logs')->latest('id')->limit(150)->get()];
    }

    public function account(Request $r,?int $id=null) {
        $v=$r->validate([
            'name'=>[$id?'prohibited':'required','string','regex:/^[a-zA-Z0-9_.-]{1,64}$/D','unique:users,name'],
            'password'=>[$id?'nullable':'required','string','min:12','max:72'],
            'enabled'=>'sometimes|boolean','role'=>'sometimes|in:admin,user',
            'max_running'=>'sometimes|integer|min:1|max:100',
        ],['name.unique'=>'账号已存在','name.regex'=>'账号使用字母、数字、点、下划线或连字符','password.min'=>'密码至少 12 位']);
        abort_if(strlen($v['password']??'')>72,422,'密码最多 72 字节');
        return DB::transaction(function() use($r,$id,$v) {
            $admins=User::where('role','admin')->where('enabled',true)->lockForUpdate()->pluck('id');
            $u=$id ? User::lockForUpdate()->findOrFail($id) : new User(['name'=>$v['name']]);
            $u->enabled=$v['enabled']??($id?$u->enabled:true);
            $u->role=$v['role']??($id?$u->role:'user');
            $u->max_running=$v['max_running']??($id?$u->max_running:1);
            if ($admins->contains($id) && (!$u->enabled || !$u->isAdmin())) {
                abort_if($admins->count()<=1,409,'必须保留至少一个可用管理员');
                abort_if($r->user()->id===$id,409,'不能停用或降级当前账号');
                if (!$u->isAdmin()) {
                    $assigned=DB::table('directory_user')->where('user_id',$id)->pluck('directory_id');
                    abort_if($u->devices()->whereNotIn('directory_id',$assigned)->exists(),409,'请先授权该账号已有设备所在的目录');
                }
            }
            if (isset($v['password'])) $u->password=Hash::make($v['password']);
            if ($id && $u->isDirty(['password','enabled','role'])) $u->session_version++;
            $labels=['enabled'=>'登录状态','password'=>'密码','role'=>'角色','max_running'=>'运行上限'];
            $changes=array_intersect_key($labels,$u->getDirty());
            $u->save();
            Access::log($r->user(),$id?'修改账号 '.implode('、',$changes):'创建账号',$u->name);
            return ['id'=>$u->id];
        });
    }

    public function directories(Request $r) {
        $dirs=Access::directories($r->user())->get();
        if ($r->user()->isAdmin()) {
            $members=DB::table('directory_user')->get()->groupBy('directory_id');
            $counts=DB::table('devices')->selectRaw('directory_id,count(*) as total')->groupBy('directory_id')->pluck('total','directory_id');
            foreach ($dirs as $d) {
                $d->members=$members->get($d->id,collect())->pluck('user_id')->values();
                $d->count=$counts[$d->id]??0;
            }
        }
        return ['directories'=>$dirs];
    }

    public function saveDirectory(Request $r,?int $id=null) {
        $v=$r->validate(['name'=>['required','string','max:64',Rule::unique('directories','name')->ignore($id)]],
            ['name.unique'=>'目录名已存在']);
        return DB::transaction(function() use($r,$id,$v) {
            $q=DB::table('directories');
            $row=['name'=>$v['name'],'updated_at'=>now()];
            if ($id) {
                abort_unless($q->lockForUpdate()->find($id),404);
                $q->where('id',$id)->update($row);
                $action='重命名目录';
            } else {
                $id=$q->insertGetId($row+['created_at'=>now()]);
                $action='新建目录';
            }
            Access::log($r->user(),$action,$id.' · '.$v['name']);
            return ['id'=>$id];
        });
    }

    public function members(Request $r,int $id) {
        $v=$r->validate(['members'=>'present|array','members.*'=>'integer|distinct|exists:users,id']);
        DB::transaction(function() use($id,$r,$v) {
            $d=DB::table('directories')->lockForUpdate()->find($id);
            abort_unless($d,404);
            $blocked=DB::table('devices')->join('users','users.id','=','devices.user_id')
                ->where('directory_id',$id)->where('users.role','user')->whereNotIn('user_id',$v['members'])->exists();
            abort_if($blocked,409,'请先将该用户的设备移至其他已授权目录，再撤销权限');
            DB::table('directory_user')->where('directory_id',$id)->delete();
            foreach($v['members'] as $user) {
                DB::table('directory_user')->insert(['user_id'=>$user,'directory_id'=>$id]);
            }
            Access::log($r->user(),'更新目录授权',$d->name.' · '.count($v['members']).' 人');
        });
        return ['ok'=>true];
    }

    public function remove(Request $r,int $id) {
        DB::transaction(function() use($id,$r) {
            $d=DB::table('directories')->lockForUpdate()->find($id);
            abort_unless($d,404);
            abort_if(DB::table('devices')->where('directory_id',$id)->exists(),409,'请先移走目录中的设备');
            DB::table('directories')->where('id',$id)->delete();
            Access::log($r->user(),'删除目录',$d->name);
        });
        return ['ok'=>true];
    }
}
