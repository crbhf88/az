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

    public static function parse(string $line, string $protocol): array {
        $line=trim($line);
        if (str_contains($line,'://')) {
            $url=parse_url($line);
            abort_if(!$url || isset($url['query']) || isset($url['fragment']) || !in_array($url['path']??'',['','/']),422,'代理 URL 格式错误');
            return self::endpoint(['host'=>$url['host']??'', 'port'=>$url['port']??0,'protocol'=>strtolower($url['scheme']??''),
                'username'=>rawurldecode($url['user']??''),'password'=>rawurldecode($url['pass']??'')]);
        }
        $fields=explode(':',$line,4);
        abort_unless(in_array(count($fields),[2,4]),422,'每行填写 host:port 或 host:port:user:password');
        return self::endpoint(['host'=>$fields[0],'port'=>$fields[1],'protocol'=>$protocol,
            'username'=>$fields[2]??'', 'password'=>$fields[3]??'']);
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

    public static function extract(string $raw,array $provider,array $defaults): array {
        $decoded=json_decode($raw,true);
        $ttl=(int)$provider['ttl'];
        if (is_array($decoded)) {
            $mapped=[];
            foreach (['host','port','username','password','ttl','expires'] as $key) {
                $path=$provider['mapping'][$key]??$key;
                $value=data_get($decoded,$path);
                if ($value!==null && $value!=='') {
                    abort_unless(is_string($value) || is_int($value),422,'提取字段格式不正确');
                    $mapped[$key]=$value;
                }
            }
            if (!isset($mapped['host'])) $mapped['host']=$decoded['ip']??null;
            if (isset($mapped['ttl'])) $ttl=(int)$mapped['ttl'];
            if (isset($mapped['expires'])) $ttl=(int)$mapped['expires']-time();
        } else {
            $mapped=array_filter(self::parse(preg_split('/\R/',trim($raw))[0],$defaults['protocol']),
                fn($v)=>$v!=='' && $v!==false && $v!==null);
        }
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
