<?php
use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void {
        Schema::create('proxy_providers', function (Blueprint $t) {
            $t->id();
            $t->foreignId('user_id')->constrained();
            $t->text('config');
        });
        Schema::create('proxies', function (Blueprint $t) {
            $t->id();
            $t->foreignId('user_id')->constrained();
            $t->foreignId('provider_id')->nullable()->constrained('proxy_providers');
            $t->string('name',64);
            $t->string('kind',16);
            $t->string('protocol',8);
            $t->text('config');
            $t->string('exit_ip',45)->nullable();
            $t->integer('latency')->nullable();
            $t->string('status',16)->default('pending');
            $t->timestamps();
            $t->unique(['user_id','name']);
        });
        Schema::create('proxy_pools', function (Blueprint $t) {
            $t->id();
            $t->foreignId('user_id')->constrained();
            $t->string('name',64);
            $t->unsignedInteger('interval_minutes')->default(0);
            $t->unique(['user_id','name']);
        });
        Schema::create('proxy_pool_members', function (Blueprint $t) {
            $t->id();
            $t->foreignId('pool_id')->constrained('proxy_pools')->cascadeOnDelete();
            $t->foreignId('proxy_id')->constrained('proxies');
            $t->unique(['pool_id','proxy_id']);
        });
        Schema::create('device_proxy_bindings', function (Blueprint $t) {
            $t->uuid('device_id')->primary();
            $t->foreign('device_id')->references('id')->on('devices')->cascadeOnDelete();
            $t->foreignId('proxy_id')->nullable()->constrained('proxies');
            $t->foreignId('pool_id')->nullable()->constrained('proxy_pools');
            $t->foreignId('current_id')->nullable()->constrained('proxies');
            $t->string('status',16)->default('pending');
            $t->text('lease')->nullable();
            $t->unsignedBigInteger('expires')->default(0);
            $t->unsignedBigInteger('renew_at')->default(0);
            $t->unsignedBigInteger('rotate_at')->default(0);
            $t->unsignedBigInteger('next_check')->default(0)->index();
            $t->unsignedInteger('failures')->default(0);
            $t->string('exit_ip',45)->nullable();
            $t->integer('latency')->nullable();
            $t->string('version',40)->nullable();
            $t->string('message')->nullable();
            $t->unsignedBigInteger('checked_at')->nullable();
        });
        Schema::create('proxy_logs', function (Blueprint $t) {
            $t->id();
            $t->foreignId('user_id')->constrained();
            $t->uuid('device_id')->nullable();
            $t->unsignedBigInteger('proxy_id')->nullable();
            $t->string('message');
            $t->timestamp('created_at')->useCurrent();
        });
    }
    public function down(): void {
        foreach (['proxy_logs','device_proxy_bindings','proxy_pool_members','proxy_pools','proxies','proxy_providers'] as $table)
            Schema::dropIfExists($table);
    }
};
