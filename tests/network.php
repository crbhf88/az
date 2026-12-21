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
$examples=[
    'colon'=>'proxy.example:1080:demo:secret',
    'url'=>'socks5://demo:secret@proxy.example:1080',
    'auth_first'=>'demo:secret@proxy.example:1080',
    'host_first'=>'proxy.example:1080@demo:secret',
];
foreach ($examples as $format=>$line) {
    $ep=Source::parse($line,'http');
    verify($ep===Source::parse($line,'http',$format) && $ep['host']==='proxy.example' && $ep['port']===1080 &&
        $ep['username']==='demo' && $ep['password']==='secret' && $ep['protocol']===($format==='url'?'socks5':'http'),
        'auto and explicit '.$format);
}
foreach (['demo:p@ss:word@proxy.example:1080','proxy.example:1080@demo:p@ss:word','proxy.example:1080:demo:p@ss:word'] as $line)
    verify(Source::parse($line,'http')['password']==='p@ss:word','password with separators');
verify(Source::parse('proxy.example:1080@name:1234','socks5')['host']==='proxy.example','numeric password after host');
verify(Source::parse('name:1234@proxy.example:1080','socks5')['host']==='proxy.example','numeric password before host');
verify(Source::parse('a.example:1234@b.example:1080','socks5','auth_first')['host']==='b.example','manual disambiguation');

request()->setUserResolver(fn()=>User::find($uid));
$batch=fn($lines)=>(new App\ProxyController)->batch(Illuminate\Http\Request::create('/api/proxies/import','POST',
    ['lines'=>$lines,'protocol'=>'http','format'=>'auto']));
$result=$batch("\xEF\xBB\xBF".implode("\r\n\r\n",$examples)."\nproxy.example:1080");
$imported=DB::table('proxies')->where('name','like','导入-%')->get();
verify($result['count']===5 && $imported->count()===5 && $imported->where('protocol','socks5')->count()===1 &&
    !str_contains($imported->toJson(),'secret'),'encrypted mixed import with blank lines');
foreach (["proxy.example:1080\n\ninvalid:line:secret"=>'第 3 行',
          "proxy.example:1080\n127.0.0.1:1080"=>'第 2 行',
          'a.example:1234@b.example:1080'=>'指定导入格式',
          str_repeat("proxy.example:1080\n",201)=>'200'] as $input=>$reason) {
    try {
        $batch($input);
        throw new RuntimeException('invalid batch accepted');
    } catch (\Symfony\Component\HttpKernel\Exception\HttpException $e) {
        verify($e->getStatusCode()===422 && str_contains($e->getMessage(),$reason) && !str_contains($e->getMessage(),'secret') &&
            DB::table('proxies')->where('name','like','导入-%')->count()===5,'batch rollback and safe error '.$reason);
    }
}
$auto=['mapping'=>[],'ttl'=>600];
foreach ([
    '{"data":[{"ip":"proxy.example","port":"1234"}]}',
    '{"data":{"list":["proxy.example:1234"]}}',
    '["proxy.example:1234"]',
    '{"host":"proxy.example","port":1234}',
    '{"ip":"proxy.example:1234"}',
    "\xEF\xBB\xBFproxy.example:1234\r\nsecond.example:5678",
] as $sample) {
    [$address,$expires]=Source::extract($sample,$auto,$defaults);
    verify($address['host']==='proxy.example' && $address['port']===1234 &&
        $address['username']===$defaults['username'] && $address['udp'] && abs($expires-time()-600)<=1,'API first proxy, defaults and lease');
}
foreach ([
    "8.8.8.8 not added to whitelist\r\n"=>'8.8.8.8',
    '{"msg":"8.8.8.8 not added to whitelist","data":[]}'=>'白名单',
    'secret not in the whitelist'=>'白名单',
    'secret error'=>'提取 API',
    '{"error":"secret","data":[]}'=>'提取 API',
] as $sample=>$hint) {
    try {
        Source::extract($sample,$auto,$defaults);
        throw new RuntimeException('invalid API response accepted');
    } catch (\Symfony\Component\HttpKernel\Exception\HttpException $e) {
        verify($e->getStatusCode()===422 && str_contains($e->getMessage(),$hint) &&
            !str_contains($e->getMessage(),'secret') && !str_contains($e->getMessage(),'每行填写'),'API diagnostic without credentials');
    }
}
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
