<?php
use App\ProxyController;
use Illuminate\Support\Facades\Route;

Route::controller(ProxyController::class)->middleware('throttle:90,1')->group(function () {
    Route::get('proxies','index');
    Route::post('proxies','save');
    Route::post('proxies/import','batch');
    Route::patch('proxies/{id}','save')->whereNumber('id');
    Route::delete('proxies/{id}','remove')->whereNumber('id');
    Route::post('proxies/{id}/test','test')->whereNumber('id');
    Route::post('proxy-providers/{id}/fetch','fetch')->whereNumber('id');
    Route::post('proxy-pools','pool');
    Route::patch('proxy-pools/{id}','pool')->whereNumber('id');
    Route::delete('proxy-pools/{id}','removePool')->whereNumber('id');
    Route::get('devices/{id}/network','network')->whereUuid('id');
    Route::put('devices/{id}/proxy','network')->whereUuid('id');
    Route::post('devices/{id}/proxy/rotate','network')->whereUuid('id');
    Route::post('devices/{id}/network/test','network')->whereUuid('id');
});
