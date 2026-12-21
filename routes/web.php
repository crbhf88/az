<?php
use App\DeviceController;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\Hash;
use Illuminate\Support\Facades\Route;

Route::get('/', fn() => response()->file(public_path('index.html'), ['Cache-Control'=>'no-store']));
Route::prefix('api')->group(function () {
    $session=function(Request $r) {
        $u=$r->user();
        return ['name'=>$u?->name,'role'=>$u?->role,'id'=>$u?->id,'max_running'=>$u?->max_running,'csrf'=>csrf_token(),'site'=>config('app.name')];
    };
    Route::get('session',function(Request $r) use($session) {
        if ($r->user()) return (new App\AccountGuard)->handle($r,$session);
        return $session($r);
    });
    Route::post('login', function (Request $r) use($session) {
        $credentials = $r->validate(['name'=>'required|string|max:64', 'password'=>'required|string|max:72']);
        abort_unless(Auth::attempt($credentials+['enabled'=>true]), 401, '账号或密码错误');
        $r->session()->regenerate();
        $r->session()->put('account_version',$r->user()->session_version);
        return $session($r);
    })->middleware('throttle:8,1');

    Route::middleware(['auth','auth.session',App\AccountGuard::class])->group(function () {
        Route::post('logout', function (Request $r) {
            Auth::logout();
            $r->session()->invalidate();
            $r->session()->regenerateToken();
            return ['csrf'=>csrf_token()];
        });
        Route::post('password', function (Request $r) {
            $data = $r->validate(['current'=>'required|current_password','password'=>'required|string|min:12|max:72'],
                ['current.current_password'=>'当前密码错误','password.min'=>'新密码至少需要 12 个字符']);
            abort_if(strlen($data['password']) > 72, 422, '新密码不能超过 72 字节');
            $r->user()->update(['password'=>Hash::make($data['password'])]);
            $r->session()->regenerate();
            return ['csrf'=>csrf_token()];
        })->middleware('throttle:6,1');
        require __DIR__.'/admin.php';
        require __DIR__.'/proxy.php';
        Route::controller(DeviceController::class)->prefix('devices')->group(function () {
            Route::get('/', 'index');
            Route::post('batch','batch')->middleware('throttle:120,1,batch');
            Route::post('/', 'create')->middleware('throttle:12,1');
            Route::match(['patch','delete'], '{id}', 'change')->whereUuid('id');
            Route::post('{id}/{action}', 'change')->whereUuid('id')->whereIn('action',['start','stop','restart','enable-camera']);
            Route::post('{id}/gmail/{operation}', 'gmail')->whereUuid('id')
                ->whereIn('operation',['install','open'])->middleware('throttle:15,1,gmail');
            Route::get('{id}/stream','stream')->whereUuid('id');
            Route::post('{id}/camera/{operation}','camera')->whereUuid('id')
                ->whereIn('operation',['start','frame','stop'])->middleware('throttle:1000,1,camera');
            Route::post('{id}/input','input')->whereUuid('id')->middleware('throttle:900,1,keyboard');
        });
    });
});
