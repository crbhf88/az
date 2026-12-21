<?php
// SQLite in memory and a simulated agent. No live user, Redis or Docker writes.
use App\{Access,AdminController,DeviceController};
use App\Models\User;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\{DB,Http};
use Symfony\Component\HttpKernel\Exception\HttpException;
require __DIR__.'/../vendor/autoload.php';
$app=require __DIR__.'/../bootstrap/app.php';
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
config(['database.default'=>'sqlite','database.connections.sqlite.database'=>':memory:','cache.default'=>'array']);
if (DB::connection()->getDatabaseName()!==':memory:') throw new RuntimeException('test db');
foreach (glob(__DIR__.'/../database/migrations/*.php') as $file) (require $file)->up();
function checkCase(bool $test,string $label) {
    if (!$test) throw new RuntimeException($label);
    echo "PASS $label\n";
}
function req(User $user,array $data=[],string $method='POST'):Request {
    $r=Request::create('/',$method,$data);
    $r->setUserResolver(fn()=>$user);
    return $r;
}
function rejects(callable $fn,int $code,string $label) {
    try { $fn(); } catch(\Illuminate\Database\Eloquent\ModelNotFoundException $e) {
        checkCase($code===404,$label); return;
    } catch(HttpException $e) { checkCase($e->getStatusCode()===$code,$label); return; }
    throw new RuntimeException($label);
}
function account(string $name): User {
    return User::create(['name'=>$name,'password'=>'unusable'])->refresh();
}
$admin=account('manager');
$admin->role='admin';
$admin->save();
$a=account('first');
$b=account('second');
$manage=new AdminController;
$devices=new DeviceController;
$running=[];
Http::preventStrayRequests();
$limits=['max_running'=>2,'cpus'=>3,'memory_mib'=>2400,'min_available_mib'=>1100];
Http::fake(function($r) use(&$running,&$limits) {
    $p=$r->data();
    if ($p['action']==='resource-set') $limits=$p['limits'];
    if (in_array($p['action'],['resource-get','resource-set'])) return Http::response(['limits'=>$limits]);
    if ($p['action']==='create' && count($running)>=$limits['max_running'])
        return Http::response(['ok'=>true,'running'=>false,'reason'=>'主机已满']);
    if ($p['action']==='list') {
        $states=[];
        foreach($p['ids'] as $id) $states[$id]=['state'=>isset($running[$id])?'running':'stopped'];
        return Http::response(['states'=>$states,'active'=>count($running),'limit'=>2]);
    }
    if (in_array($p['action'],['start','restart','create'])) $running[$p['id']]=true;
    elseif($p['action']==='stop') unset($running[$p['id']]);
    elseif ($p['action']==='gmail-install') return Http::response(['gmail'=>'installing']);
    elseif ($p['action']==='gmail-open') return Http::response(['ok'=>true]);
    else throw new RuntimeException('unexpected action');
    return Http::response(['ok'=>true,'running'=>true]);
});
rejects(fn()=>$manage->account(req($admin,['enabled'=>false]),$admin->id),409,'protect last admin');
$id=$manage->saveDirectory(req($admin,['name'=>'team']))['id'];
$input=['name'=>'device','resolution'=>'540x960','directory_id'=>$id];
rejects(fn()=>$devices->create(req($a,$input)),403,'directory grant required');
$manage->members(req($admin,['members'=>[$a->id,$b->id]]),$id);
$first=$devices->create(req($a,$input))->getData()->id;
$second=$devices->create(req($b,$input))->getData()->id;
checkCase(Access::devices($a)->pluck('id')->all()===[$first],'same directory isolation');
checkCase(count($devices->index(req($admin))['devices'])===2,'admin sees both owners');
$offline=$devices->create(req($a,array_replace($input,['name'=>'another'])))->getData();
checkCase(!$offline->started && str_contains($offline->reason,'账号') && !isset($running[$offline->id]),'create at user quota');
rejects(fn()=>$devices->change(req($a),$offline->id,'start'),409,'running quota');
$full=$devices->create(req($admin,$input))->getData();
checkCase(!$full->started && $full->reason==='主机已满','create at host quota');
rejects(fn()=>$manage->resources(req($a)),403,'resource read denied');
rejects(fn()=>$manage->saveResources(req($a,$limits)),403,'resource write denied');
try {
    $manage->saveResources(req($admin,['max_running'=>0]+$limits));
    throw new RuntimeException('invalid limit');
} catch (Illuminate\Validation\ValidationException $e) {
    checkCase(isset($e->errors()['max_running']),'reject invalid limit');
}
$manage->saveResources(req($admin,['max_running'=>'3','extra'=>'ignored']+$limits,'PUT'));
checkCase($manage->resources(req($admin))['limits']['max_running']===3 && count($limits)===4,'admin updates resources');
checkCase(DB::table('operation_logs')->where('action','修改主机资源')->exists(),'resource audit');
$saved=$devices->create(req($admin,['name'=>'saved','auto_start'=>false]+$input))->getData();
checkCase(!$saved->started && $saved->reason==='' && !isset($running[$saved->id]),'explicit offline creation');
$devices->change(req($admin),$saved->id,'start');
checkCase(isset($running[$saved->id]),'manual start after offline creation');
rejects(fn()=>$manage->remove(req($admin),$id),409,'non-empty directory');
rejects(fn()=>$manage->members(req($admin,['members'=>[]]),$id),409,'cannot revoke with devices');
$results=$devices->batch(req($a,['ids'=>[$second,$first],'action'=>'stop']))['results'];
checkCase(!$results[0]['ok'] && $results[1]['ok'] && isset($running[$second]),'batch enforces access per device');
$manage->members(req($admin,['members'=>[$a->id]]),1);
$input['directory_id']=1;
rejects(fn()=>$devices->change(req($a,$input,'PATCH'),$first),403,'owner cannot move');
rejects(fn()=>$devices->change(req($admin,$input,'PATCH'),$second),403,'move requires destination grant');
$devices->change(req($admin,$input,'PATCH'),$first);
checkCase(Access::devices($a)->findOrFail($first)->directory_id===1,'admin move preserves owner');
checkCase(DB::table('operation_logs')->where('action','批量关机')->exists(),'batch audit');
rejects(fn()=>$devices->gmail(req($b,[]),$first,'install'),404,'cross-user Gmail install denied');
rejects(fn()=>$devices->gmail(req($b,[]),$first,'open'),404,'cross-user Gmail open denied');
checkCase($devices->gmail(req($a,[]),$first,'install')->status()===202,'owner can request Gmail install');
checkCase($devices->gmail(req($admin,[]),$second,'open')->status()===200,'admin can open Gmail');
