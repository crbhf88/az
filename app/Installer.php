<?php
namespace App;

use Illuminate\Support\Facades\{DB,Hash};
use Illuminate\Contracts\Console\Kernel;

final class Installer {
    private string $dir;
    public function __construct(private string $root) {
        $this->dir=$root.'/storage/app/desk-install';
    }

    private function installed(): bool {
        return is_file($this->root.'/.env') || is_file($this->dir.'/.env') || is_file($this->dir.'/installed.lock');
    }

    private function reply(array $body,int $code=200): never {
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: no-store');
        http_response_code($code);
        echo json_encode($body,JSON_UNESCAPED_UNICODE);
        exit;
    }

    private function requireValue(bool $test,string $msg,int $status=422): void {
        if (!$test) $this->reply(['message'=>$msg],$status);
    }

    private function verifyTicket(): void {
        $ticket=$this->dir.'/ticket';
        $permissions='网站进程无法读取安装口令。宝塔站点请在项目根目录用 root 运行 php deploy/prepare-install.php 修复权限';
        foreach ([$this->root.'/storage',$this->root.'/storage/app',$this->dir] as $path) {
            if (is_dir($path)) $this->requireValue(is_executable($path),$permissions,403);
        }
        $generate='请在当前站点项目根目录运行 sudo -u www php deploy/prepare-install.php';
        $this->requireValue(is_file($ticket),'未找到安装口令。'.$generate,403);
        $this->requireValue(is_readable($ticket),$permissions,403);
        $this->requireValue(filemtime($ticket)>time()-1800,'安装口令已过期。'.$generate,403);
        $digest=@file_get_contents($ticket);
        $this->requireValue(is_string($digest),$permissions,403);
        $this->requireValue(strlen($digest)===64,'安装口令文件异常。'.$generate,403);
        $this->requireValue(hash_equals($digest,hash('sha256',$_SERVER['HTTP_X_INSTALL_TOKEN']??'')),'安装口令无效，请输入最近一次生成的口令',403);
    }

    // The wizard must not depend on a functioning database, Redis or application key.
    public function dispatch(): void {
        $path=parse_url($_SERVER['REQUEST_URI'],PHP_URL_PATH);
        $wizard=$path==='/install'||str_starts_with($path,'/api/install');
        if ($this->installed()) {
            if ($wizard) $this->reply(['message'=>'站点已安装'],404);
            return;
        }
        if ($path==='/install') {
            header('Cache-Control: no-store');
            readfile($this->root.'/public/index.html');
            exit;
        }
        if ($path==='/api/session') $this->reply(['install'=>true]);
        if (!$wizard) {
            if (str_starts_with($path,'/api/')) $this->reply(['message'=>'尚未安装'],503);
            header('Location: /install');
            exit;
        }
        $this->requireValue($_SERVER['REQUEST_METHOD']==='POST' && in_array($path,[
            '/api/install/check','/api/install/mysql','/api/install/redis','/api/install/finish'],true),'无效请求',404);
        $this->verifyTicket();
        $this->requireValue((int)($_SERVER['CONTENT_LENGTH']??0)<16384,'参数过长');
        $v=json_decode(file_get_contents('php://input'),true);
        $this->requireValue(is_array($v),'参数无效');
        foreach($v as $value) $this->requireValue(is_string($value)&&strlen($value)<=512&&!preg_match('/[\x00-\x1f]/',$value),'请检查输入格式');
        if ($path==='/api/install/check') $this->reply(['checks'=>$this->check()]);
        if ($path==='/api/install/mysql') { $this->mysql($v); $this->reply(['ok'=>true]); }
        if ($path==='/api/install/redis') { $this->redis($v); $this->reply(['ok'=>true]); }
        umask(0077);
        $lock=fopen($this->dir.'/installing','c');
        $this->requireValue($lock && flock($lock,LOCK_EX|LOCK_NB),'正在进行安装，请勿重复提交',409);
        clearstatcache();
        $this->requireValue(!$this->installed(),'站点已完成安装',409);
        $this->verifyTicket();
        $this->finish($v);
    }

    private function check(): array {
        $checks=['PHP ≥ 8.3'=>PHP_VERSION_ID>=80300,'写入运行目录'=>is_writable($this->dir) && is_writable($this->root.'/storage/framework') && is_writable($this->root.'/bootstrap/cache')];
        foreach(['pdo_mysql','redis','curl','mbstring','fileinfo','openssl'] as $ext) $checks['扩展 '.$ext]=extension_loaded($ext);
        $probe=[];
        if ($checks['扩展 curl']) {
            $ch=curl_init('http://localhost/rpc');
            curl_setopt_array($ch,[CURLOPT_UNIX_SOCKET_PATH=>'/run/droiddesk/agent.sock',CURLOPT_PROXY=>'',
                CURLOPT_POSTFIELDS=>'{"action":"diagnostics"}',CURLOPT_RETURNTRANSFER=>true,CURLOPT_TIMEOUT=>8]);
            $probe=json_decode((string)curl_exec($ch),true)?:[];
        }
        foreach(['agent'=>'Python 控制服务与 Pillow','docker'=>'Docker','binder'=>'Android BinderFS（需支持独立设备挂载）','android'=>'安卓与摄像头镜像','gateway'=>'代理网关镜像'] as $k=>$label)
            $checks[$label]=($probe[$k]??false)===true;
        return $checks;
    }

    private function endpoint(array $v,string $prefix): void {
        $host=$v[$prefix.'_host']??'';
        $port=$v[$prefix.'_port']??'';
        $this->requireValue((bool)preg_match('/^[a-zA-Z0-9.-]{1,253}$/D',$host) && ctype_digit($port) && $port>0 && $port<=65535,'请检查主机名和端口');
    }

    private function mysql(array $v): void {
        $this->endpoint($v,'db');
        $this->requireValue((bool)preg_match('/^[a-zA-Z0-9_-]{1,64}$/D',$v['database']??'') && ($v['db_user']??'')!=='','请检查数据库名称和账号');
        try {
            $pdo=new \PDO("mysql:host={$v['db_host']};port={$v['db_port']};dbname={$v['database']};charset=utf8mb4",$v['db_user'],$v['db_password']??'',[ \PDO::ATTR_TIMEOUT=>5 ]);
            $this->requireValue(!$pdo->query('SHOW TABLES')->fetchColumn(),'首次安装需要空数据库，已有站点请使用升级命令');
        } catch(\Throwable) { $this->reply(['message'=>'MySQL 连接失败，请检查空库、地址、账号及授权'],422); }
    }

    private function redis(array $v): void {
        $this->endpoint($v,'redis');
        try {
            $client=new \Redis();
            $ok=$client->connect($v['redis_host'],(int)$v['redis_port'],4,null,0,4);
            if (($v['redis_password']??'')!=='') $ok=$ok && $client->auth($v['redis_password']);
            $this->requireValue($ok && $client->ping(),'Redis 不可用');
        } catch(\Throwable) { $this->reply(['message'=>'Redis 连接失败，请检查地址、端口及密码'],422); }
    }

    private function finish(array $v): never {
        $this->requireValue(!in_array(false,$this->check(),true),'环境检查未通过，请返回检查页面');
        $this->requireValue((bool)preg_match('/^[a-zA-Z0-9_.-]{1,64}$/D',$v['admin']??''),'管理员账号格式无效');
        $password=$v['password']??'';
        $this->requireValue(mb_strlen($password)>=12 && strlen($password)<=72 && $password===($v['confirm']??null),'两次密码需要一致，长度至少 12 位且不超过 72 字节');
        foreach(['site','directory'] as $k) $this->requireValue(trim($v[$k]??'')!=='' && mb_strlen($v[$k])<=64,'请填写网站名称和首个目录');
        $url=rtrim($v['url']??'','/');
        $this->requireValue((bool)preg_match('~^https?://[a-zA-Z0-9.-]+(:[0-9]{1,5})?$~D',$url),'请填写正确的网站地址');
        $this->mysql($v);
        $this->redis($v);
        $settings=[
            'APP_NAME'=>trim($v['site']),'APP_KEY'=>'base64:'.base64_encode(random_bytes(32)),
            'APP_ENV'=>'production','APP_DEBUG'=>'false','APP_URL'=>$url,
            'DB_CONNECTION'=>'mysql','DB_HOST'=>$v['db_host'],'DB_PORT'=>$v['db_port'],
            'DB_DATABASE'=>$v['database'],'DB_USERNAME'=>$v['db_user'],'DB_PASSWORD'=>$v['db_password']??'',
            'REDIS_HOST'=>$v['redis_host'],'REDIS_PORT'=>$v['redis_port'],
            'SESSION_DRIVER'=>'redis','SESSION_SECURE_COOKIE'=>str_starts_with($url,'https://')?'true':'false',
            'SESSION_SAME_SITE'=>'strict','CACHE_STORE'=>'redis','LOG_CHANNEL'=>'single',
            'REDIS_PREFIX'=>'desk_'.bin2hex(random_bytes(6)).'_',
        ];
        if (($v['redis_password']??'')!=='') $settings['REDIS_PASSWORD']=$v['redis_password'];
        $raw='';
        foreach($settings as $key=>$value) $raw.=$key.'="'.addcslashes($value,"\\\"\$")."\"\n";
        $tmp=$this->dir.'/pending.env';
        $this->requireValue(file_put_contents($tmp,$raw,LOCK_EX)===strlen($raw),'无法写入配置',500);
        try {
            $app=require $this->root.'/bootstrap/app.php';
            $app->useEnvironmentPath($this->dir)->loadEnvironmentFrom('pending.env');
            $kernel=$app->make(Kernel::class);
            $kernel->bootstrap();
            $this->requireValue(config('database.connections.mysql.database')===$v['database'] &&
                config('app.key')===$settings['APP_KEY'] && !DB::select('SHOW TABLES'),'实际配置与检查结果不一致，请清理旧配置缓存');
            if ($kernel->call('migrate',['--force'=>true,'--no-interaction'=>true])!==0) throw new \RuntimeException;
            DB::transaction(function() use($v,$password){
                DB::table('directories')->where('name','默认目录')->update(['name'=>trim($v['directory'])]);
                DB::table('users')->insert(['name'=>$v['admin'],'password'=>Hash::make($password),'role'=>'admin','enabled'=>true,'created_at'=>now(),'updated_at'=>now()]);
            });
            if (!rename($tmp,$this->dir.'/.env')) throw new \RuntimeException;
            file_put_contents($this->dir.'/installed.lock',date(DATE_ATOM));
            unlink($this->dir.'/ticket');
            $this->reply(['ok'=>true]);
        } catch(\Throwable $e) {
            error_log('DroidDesk setup error '.get_class($e).' at '.basename($e->getFile()).':'.$e->getLine());
            if (is_file($tmp)) unlink($tmp);
            $this->reply(['message'=>'初始化失败，请检查数据库建表权限和服务日志。若已生成部分表，请换用空库重试。'],500);
        }
    }
}
