<?php
namespace App;

use Illuminate\Support\Facades\Auth;

final class AccountGuard {
    public function handle($request, \Closure $next, $role=null) {
        $u=$request->user();
        if (!$u || !$u->enabled || (int)$request->session()->get('account_version',0)!==$u->session_version) {
            Auth::logout();
            $request->session()->invalidate();
            $request->session()->regenerateToken();
            abort(401,'账号已停用或登录状态已失效');
        }
        abort_if($role==='admin' && !$u->isAdmin(),403,'需要管理员权限');
        return $next($request);
    }
}
