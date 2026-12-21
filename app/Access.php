<?php
namespace App;

use App\Models\{Device,User};
use Illuminate\Support\Facades\DB;

final class Access {
    public static function devices(User $user) {
        $q=Device::query();
        if (!$user->isAdmin()) {
            $q->where('user_id',$user->id)->whereIn('directory_id',
                DB::table('directory_user')->select('directory_id')->where('user_id',$user->id));
        }
        return $q;
    }

    public static function directories(User $user) {
        $q=DB::table('directories')->select('id','name')->orderBy('id');
        if (!$user->isAdmin()) {
            $q->whereIn('id',DB::table('directory_user')->select('directory_id')->where('user_id',$user->id));
        }
        return $q;
    }

    public static function destination(User $owner, ?int $id): int {
        $q=self::directories($owner);
        if ($id!==null) $q->where('id',$id);
        $dir=$q->lockForUpdate()->first();
        abort_unless($dir,403,'设备所属账号没有该目录的权限，请联系管理员');
        return $dir->id;
    }

    public static function log(User $actor,string $action,string $target,string $result='成功'): void {
        DB::table('operation_logs')->insert(['actor_id'=>$actor->id,'actor'=>$actor->name,
            'action'=>$action,'target'=>$target,'result'=>$result,'created_at'=>now()]);
    }
}
