<?php
namespace App\Models;
use Illuminate\Foundation\Auth\User as Authenticatable;

class User extends Authenticatable {
    protected $hidden = ['password','session_version'];
    protected $fillable = ['name','password'];
    protected $casts=['enabled'=>'boolean','session_version'=>'integer','max_running'=>'integer'];
    public function isAdmin(): bool { return $this->role==='admin'; }
    public function devices() {
        return $this->hasMany(Device::class);
    }
}
