<?php
namespace App\Models;
use Illuminate\Database\Eloquent\Concerns\HasUuids;
use Illuminate\Database\Eloquent\Model;

class Device extends Model {
    use HasUuids;
    protected $fillable = ['name','resolution','directory_id'];
    public function owner() { return $this->belongsTo(User::class,'user_id'); }
    protected $hidden = ['user_id'];
}
