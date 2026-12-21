<?php
use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void {
        Schema::table('proxies',fn(Blueprint $t)=>$t->string('last_error')->nullable());
    }
    public function down(): void {
        Schema::table('proxies',fn(Blueprint $t)=>$t->dropColumn('last_error'));
    }
};
