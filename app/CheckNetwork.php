<?php
namespace App;

use App\Models\Device;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Support\Facades\Cache;

class CheckNetwork implements ShouldQueue {
    public int $tries=1;
    public function __construct(public string $id) {}

    public function handle(): void {
        try {
            Cache::lock('desk-'.$this->id,90)->get(function () {
                $d=Device::find($this->id);
                $binding=DeviceNetwork::binding($this->id)->first();
                if ($d && $binding && $binding->next_check<=time()) DeviceNetwork::refresh($d);
            });
        } finally {
            Cache::forget('network-job-'.$this->id);
        }
    }
}
