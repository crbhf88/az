<?php
namespace App;

use App\Models\Device;
use Illuminate\Http\Client\ConnectionException;
use Illuminate\Support\Facades\Http;

final class Agent {
    public static function call(string $action, ?Device $device = null, array $args = []): array {
        $body = ['action' => $action];
        if ($device) {
            $body += ['id' => $device->id, 'resolution' => $device->resolution];
        }
        try {
            $result = Http::withOptions(['curl' => [CURLOPT_UNIX_SOCKET_PATH => '/run/droiddesk/agent.sock'], 'proxy' => ''])
                ->timeout(32)->post('http://localhost/rpc', $body + $args);
        } catch (ConnectionException $e) {
            abort(503, '设备控制服务暂时无法连接');
        }
        if (!$result->successful() || !is_array($result->json())) {
            abort($result->failed() ? $result->status() : 503, $result->json('message') ?: '设备服务异常');
        }
        return $result->json();
    }
}
