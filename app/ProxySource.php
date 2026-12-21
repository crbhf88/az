<?php
namespace App;

use Illuminate\Support\Facades\Crypt;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Validator;
use Illuminate\Support\Str;

final class ProxySource {
    public static function seal(array $value): string {
        return Crypt::encryptString(json_encode($value, JSON_THROW_ON_ERROR));
    }

    public static function read(string $value): array {
        return json_decode(Crypt::decryptString($value), true, 32, JSON_THROW_ON_ERROR);
    }

    public static function endpoint(array $data): array {
        $data = Validator::make($data,[
            'protocol'=>'required|in:http,socks5',
            'host'=>['required','string','max:253','regex:/^[A-Za-z0-9.-]+$/D'],
            'port'=>'required|integer|between:1,65535',
            'username'=>'nullable|string|max:255','password'=>'nullable|string|max:255',
            'udp'=>'sometimes|boolean',
        ])->validate();
        if (filter_var($data['host'],FILTER_VALIDATE_IP)) {
            abort_unless(filter_var($data['host'],FILTER_VALIDATE_IP,FILTER_FLAG_IPV4|FILTER_FLAG_GLOBAL_RANGE),422,'仅支持公网 IPv4 代理');
        }
        $data['port']=(int)$data['port'];
        $data['udp']=($data['protocol']==='socks5' && !empty($data['udp']));
        return $data;
    }

    public const FORMATS=['auto','colon','url','auth_first','host_first'];

    public static function parse(string $line, string $protocol, string $format='auto'): array {
        $line=trim($line);
        $auto=$format==='auto';
        if ($format==='url' || preg_match('~^[a-z][a-z0-9+.-]*://~i',$line)) {
            abort_unless($auto || $format==='url',422,'带协议的地址请选择自动识别或 URL 格式');
            $url=parse_url($line);
            abort_if(!$url || isset($url['query']) || isset($url['fragment']) || !in_array($url['path']??'',['','/']),422,'代理 URL 格式错误');
            return self::endpoint(['host'=>$url['host']??'', 'port'=>$url['port']??0,'protocol'=>strtolower($url['scheme']??''),
                'username'=>rawurldecode($url['user']??''),'password'=>rawurldecode($url['pass']??'')]);
        }
        // Match from the address end so passwords can contain ":" and "@".
        $address='([A-Za-z0-9.-]+):([0-9]{1,5})';
        $auth='([^:]+):(.+)';
        $colon=preg_match("~^$address(?::([^:]*):(.*))?$~D",$line,$fields);
        $first=preg_match("~^$auth@$address$~D",$line,$credentials);
        $last=preg_match("~^$address@$auth$~D",$line,$server);
        if ($auto) {
            // A numeric password can look like a port. Prefer a qualified hostname.
            if ($first && ($last || $colon)) {
                $left=str_contains(($last?$server:$fields)[1],'.');
                $right=str_contains($credentials[3],'.');
                abort_if($left===$right,422,'地址与账号有歧义，请指定导入格式');
                $first=$right;
            }
            $format=$first?'auth_first':($last?'host_first':'colon');
        }
        if ($format==='auth_first' && $first) {
            [, $username,$password,$host,$port]=$credentials;
        } elseif ($format==='host_first' && $last) {
            [, $host,$port,$username,$password]=$server;
        } elseif ($format==='colon' && $colon) {
            [, $host,$port]=$fields;
            $username=$fields[3]??'';
            $password=$fields[4]??'';
        } else abort(422,'代理格式有误，请核对地址、端口和账号密码');
        return self::endpoint(compact('host','port','protocol','username','password'));
    }

    public static function provider(array $data): array {
        $data=Validator::make($data,[
            'url'=>'required|url:http,https|max:2048','method'=>'required|in:GET,POST',
            'body'=>'nullable|string|max:4096','headers'=>'nullable|string|max:4096',
            'mapping'=>'nullable|string|max:2048','ttl'=>'required|integer|between:15,604800',
        ])->validate();
        foreach (['headers','mapping'] as $key) {
            $map=json_decode(($data[$key]??'')?:'{}',true);
            abort_unless(is_array($map) && count($map)<=32,422,'请填写 JSON 对象');
            foreach ($map as $k=>$v) abort_unless(is_string($k) && is_string($v),422,'请求头和字段映射只能使用字符串键值');
            $data[$key]=$map;
        }
        return $data;
    }

    private static function checkProviderMessage(mixed $message): void {
        if (!is_string($message)) return;
        // Never log the provider body. It can contain API keys or proxy credentials.
        if (preg_match('/^\s*([\d.]+)\s+not added to whitelist\s*$/iD',$message,$m)
            && filter_var($m[1],FILTER_VALIDATE_IP,FILTER_FLAG_IPV4|FILTER_FLAG_GLOBAL_RANGE)) {
            abort(422,"服务商提示 IP {$m[1]} 未加入白名单，请核对服务器公网出口后添加并重试");
        }
        if (preg_match('/not (?:added to|in|on) (?:the )?white\s*list|不在白名单|未加入白名单/iu',$message))
            abort(422,'服务商拒绝提取，请检查服务器出口 IP 是否已加入服务商白名单');
    }

    private static function firstRecord(array $response): mixed {
        $row=$response;
        for ($depth=0; $depth<4 && is_array($row); $depth++) {
            if (isset($row['host']) || isset($row['ip'])) break;
            $row=$row[0]??$row['data']??$row['list']??$row['proxies']??$row['result']??$row['ips']??$row['proxy']??null;
        }
        return $row;
    }

    public static function extract(string $raw,array $provider,array $defaults): array {
        $raw=trim(preg_replace('/^\xEF\xBB\xBF/','',$raw));
        $decoded=json_decode($raw,true);
        $ttl=(int)$provider['ttl'];
        $mapped=[];
        $record=$decoded??$raw;
        if (is_array($decoded)) {
            foreach (['message','msg','error'] as $field) self::checkProviderMessage($decoded[$field]??null);
            // Explicit field paths always refer to the original response.
            $record=self::firstRecord($decoded);
            $row=is_array($record)?$record:[];
            foreach (['host','port','username','password','ttl','expires'] as $key) {
                $path=$provider['mapping'][$key]??null;
                $value=$path!==null ? data_get($decoded,$path) : ($row[$key]??$decoded[$key]??null);
                if ($key==='host' && $path===null) $value??=$row['ip']??$decoded['ip']??null;
                if ($value!==null && $value!=='') {
                    abort_unless(is_string($value) || is_int($value),422,'提取字段格式不正确');
                    $mapped[$key]=$value;
                }
            }
            if (isset($mapped['ttl'])) $ttl=(int)$mapped['ttl'];
            if (isset($mapped['expires'])) $ttl=(int)$mapped['expires']-time();
        }
        if (!isset($mapped['port']) && is_string($mapped['host']??null) && str_contains($mapped['host'],':')) {
            $record=$mapped['host'];
            unset($mapped['host']);
        }
        if (!isset($mapped['host']) && is_string($record)) {
            $line=preg_split('/\R/',trim($record),2)[0];
            self::checkProviderMessage($line);
            try {
                $mapped+=array_filter(self::parse($line,$defaults['protocol']),
                    fn($v)=>$v!=='' && $v!==false && $v!==null);
            } catch (\Illuminate\Validation\ValidationException|\Symfony\Component\HttpKernel\Exception\HttpException) {
                abort(422,'提取 API 未返回有效代理，请检查服务商授权、剩余流量和返回格式');
            }
        }
        abort_unless(isset($mapped['host'],$mapped['port']),422,'提取 API 未返回代理地址和端口，请检查授权、JSON 字段映射或改用文本格式');
        abort_if($ttl<5 || $ttl>604800,422,'代理有效期不在可用范围');
        return [self::endpoint($mapped+$defaults),time()+$ttl];
    }

    public static function acquire(object $proxy, ?string $device=null): array {
        $defaults=self::read($proxy->config);
        $tag=Str::random(12);
        $expand=fn($v)=>strtr($v??'',['{session}'=>$tag,'{device}'=>$device??'test']);
        foreach (['username','password'] as $key) $defaults[$key]=$expand($defaults[$key]??'');
        if (!$proxy->provider_id) return [self::endpoint($defaults),0];
        $provider=self::read(DB::table('proxy_providers')->where('user_id',$proxy->user_id)->find($proxy->provider_id)->config);
        $source=$provider;
        foreach (['url','body'] as $key) $source[$key]=$expand($source[$key]??'');
        $source['headers']=array_map($expand,$source['headers']);
        $raw=Agent::call('proxy-fetch',null,['source'=>$source])['response'];
        return self::extract($raw,$provider,$defaults);
    }
}
