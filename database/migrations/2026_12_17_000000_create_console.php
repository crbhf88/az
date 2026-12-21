<?php
use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void {
        Schema::create('users', function (Blueprint $table) {
            $table->id();
            $table->string('name', 64)->unique();
            $table->string('password');
            $table->timestamps();
        });
        Schema::create('devices', function (Blueprint $table) {
            $table->uuid('id')->primary();
            $table->foreignId('user_id')->constrained()->restrictOnDelete();
            $table->string('name', 48);
            $table->string('resolution', 12);
            $table->timestamps();
            $table->unique(['user_id','name']);
        });
    }
    public function down(): void {
        Schema::dropIfExists('devices');
        Schema::dropIfExists('users');
    }
};
