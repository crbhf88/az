<?php
use App\Models\User;
use Illuminate\Support\Facades\Artisan;
use Illuminate\Support\Facades\Hash;

Artisan::command('desk:user {name} {--admin : 设为管理员}', function () {
    $name = $this->argument('name');
    $password = $this->secret('输入新密码（至少 12 位）');
    if (!preg_match('/^[a-zA-Z0-9_.-]{1,64}$/D', $name) || strlen((string)$password) < 12 || strlen($password) > 72) {
        $this->error('账号格式有误，或密码长度不在 12 到 72 字节之间');
        return 1;
    }
    $u=User::firstOrNew(['name'=>$name]);
    $u->password=Hash::make($password);
    if ($this->option('admin')) $u->role='admin';
    if ($u->exists) $u->session_version++;
    $u->save();
    $this->info('账号已保存');
});

Artisan::command('desk:monitor', function () {
    do {
        $ids=Illuminate\Support\Facades\DB::table('device_proxy_bindings')->where('next_check','<=',time())->pluck('device_id');
        foreach ($ids as $id) {
            if (Illuminate\Support\Facades\Cache::add('network-job-'.$id,1,90)) {
                Illuminate\Support\Facades\Queue::connection('redis')->pushOn('droiddesk-net',new App\CheckNetwork($id));
            }
        }
        sleep(4);
    } while (true);
});
