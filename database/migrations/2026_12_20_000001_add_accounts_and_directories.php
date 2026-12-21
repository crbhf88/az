<?php
use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void {
        Schema::table('users',function(Blueprint $t) {
            $t->string('role',12)->default('user');
            $t->boolean('enabled')->default(true);
            $t->unsignedSmallInteger('max_running')->default(1);
            $t->unsignedInteger('session_version')->default(0);
        });
        Schema::create('directories',function(Blueprint $t) {
            $t->id();
            $t->string('name',64)->unique();
            $t->timestamps();
        });
        Schema::create('directory_user',function(Blueprint $t) {
            $t->foreignId('directory_id')->constrained()->cascadeOnDelete();
            $t->foreignId('user_id')->constrained()->cascadeOnDelete();
            $t->primary(['directory_id','user_id']);
        });
        Schema::create('operation_logs',function(Blueprint $t) {
            $t->id();
            $t->unsignedBigInteger('actor_id');
            $t->string('actor',64);
            $t->string('action',64);
            $t->string('target',160);
            $t->string('result',32);
            $t->timestamp('created_at');
        });
        $dir=DB::table('directories')->insertGetId(['name'=>'默认目录','created_at'=>now(),'updated_at'=>now()]);
        Schema::table('devices',function(Blueprint $t) use($dir) {
            $t->foreignId('directory_id')->default($dir)->constrained()->restrictOnDelete();
        });
        DB::table('users')->where('name','admin')->update(['role'=>'admin']);
        foreach(DB::table('users')->pluck('id') as $id) {
            DB::table('directory_user')->insert(['directory_id'=>$dir,'user_id'=>$id]);
        }
    }
    public function down(): void {
        Schema::table('devices',fn(Blueprint $t)=>$t->dropConstrainedForeignId('directory_id'));
        foreach(['operation_logs','directory_user','directories'] as $table) Schema::dropIfExists($table);
        Schema::table('users',fn(Blueprint $t)=>$t->dropColumn(['role','enabled','max_running','session_version']));
    }
};
