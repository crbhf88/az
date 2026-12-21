<?php
// In-memory DB and a simulated provider/agent. Never touches a Docker container.
use App\DeviceNetwork as Net;
use App\Models\User;
use App\ProxySource as Source;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Http;

require __DIR__.'/../vendor/autoload.php';
$app=require __DIR__.'/../bootstrap/app.php';
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
config(['database.default'=>'sqlite','database.connections.sqlite.database'=>':memory:']);
if (DB::connection()->getDatabaseName()!==':memory:') throw new RuntimeException('test db');
foreach (glob(__DIR__.'/../database/migrations/*.php') as $file) (require $file)->up();
function verify($value,$case) {
    if (!$value) throw new RuntimeException($case);
    echo "PASS $case\n";
}
$uid=User::create(['name'=>'example','password'=>'disabled'])->id;
$device=User::find($uid)->devices()->create(['name'=>'one','resolution'=>'720x1280']);
$url='https://proxy.example/api?token=secret';
$provider=Source::provider(['url'=>$url,'method'=>'POST','ttl'=>120,'headers'=>'{"Authorization":"token"}',
    'mapping'=>'{"host":"data.0.address","port":"data.0.port","ttl":"data.0.ttl"}']);
$pid=DB::table('proxy_providers')->insertGetId(['user_id'=>$uid,'config'=>Source::seal($provider)]);
$defaults=['protocol'=>'socks5','username'=>'user-{session}','password'=>'hidden','udp'=>true];
$proxy=DB::table('proxies')->insertGetId(['user_id'=>$uid,'provider_id'=>$pid,'kind'=>'api','protocol'=>'socks5',
    'name'=>'example','config'=>Source::seal($defaults)]);
$static=DB::table('proxies')->insertGetId(['user_id'=>$uid,'kind'=>'static','protocol'=>'http','name'=>'backup',
    'config'=>Source::seal(Source::parse('http://someone:p%40ss@proxy.example:3456','http'))]);
$pool=DB::table('proxy_pools')->insertGetId(['user_id'=>$uid,'name'=>'pool','interval_minutes'=>10]);
foreach ([$proxy,$static] as $line) DB::table('proxy_pool_members')->insert(['pool_id'=>$pool,'proxy_id'=>$line]);
verify(!str_contains(DB::table('proxy_providers')->value('config'),'secret'),'provider encryption');
verify(Source::parse('http://someone:p%40ss@proxy.example:3456','socks5')['password']==='p@ss','encoded credentials');
verify(Source::extract('proxy.example:1234:user:pass',$provider,$defaults)[0]['port']===1234,'plain text response');
$fetches=0;
$active=null;
$dead=false;
Http::preventStrayRequests();
Http::fake(function ($r) use (&$fetches,&$active,&$dead) {
    $data=$r->data();
    switch ($data['action']) {
        case 'proxy-fetch':
            $fetches++;
            return Http::response(['response'=>json_encode(['data'=>[['address'=>'node.example','port'=>1100+$fetches,'ttl'=>240]]])]);
        case 'network-apply':
            $active=isset($data['endpoint'])?$data:null;
            return Http::response(['status'=>$active?'ready':'blocked']);
        case 'network-check':
            if (!$active) return Http::response(['status'=>'blocked']);
            $status=$dead && $active['endpoint']['protocol']==='socks5'?'failed':'ready';
            return Http::response(['status'=>$status,'version'=>$active['version'],'exit_ip'=>'203.0.113.8','latency'=>20]);
        default: throw new RuntimeException('unexpected agent call');
    }
});
Net::bind($device,Net::selection($uid,'pool:'.$pool),true);
Net::refresh($device);
$get=fn()=>Net::binding($device->id)->first();
verify($get()->status==='ready' && $active['endpoint']['port']===1101,'dynamic JSON mapping');
verify(!str_contains(json_encode(Net::view($get())),'hidden'),'no credentials in network response');
$username=$active['endpoint']['username'];
Net::refresh($device);
verify($fetches===1 && $active['endpoint']['username']===$username,'sticky session');
Net::update($device,['renew_at'=>time()-1]);
Net::refresh($device);
verify($fetches===2 && $active['endpoint']['port']===1102 && $active['endpoint']['username']!==$username,'renewal');
$dead=true;
for($i=1;$i<=2;$i++) Net::refresh($device);
verify($get()->current_id===$proxy && $get()->failures===2,'retain on transient failures');
Net::refresh($device);
verify($get()->current_id===$static && $get()->status==='ready','fail over on third failure');
$dead=false;
Net::refresh($device,true);
verify($get()->current_id===$proxy,'manual rotation');
Net::update($device,['rotate_at'=>time()-1]);
Net::refresh($device);
verify($get()->current_id===$static,'timed rotation');
