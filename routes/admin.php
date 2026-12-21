<?php
use App\{AdminController,AccountGuard};
use Illuminate\Support\Facades\Route;

Route::get('directories',[AdminController::class,'directories']);
Route::prefix('admin')->middleware([AccountGuard::class.':admin','throttle:120,1'])
    ->controller(AdminController::class)->group(function() {
        Route::get('resources','resources');
        Route::put('resources','saveResources');
        Route::get('users','users');
        Route::post('users','account');
        Route::patch('users/{id}','account')->whereNumber('id');
        Route::get('directories','directories');
        Route::post('directories','saveDirectory');
        Route::patch('directories/{id}','saveDirectory')->whereNumber('id');
        Route::put('directories/{id}/users','members')->whereNumber('id');
        Route::delete('directories/{id}','remove')->whereNumber('id');
        Route::get('logs','logs');
    });
