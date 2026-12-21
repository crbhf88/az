<?php
require __DIR__.'/../vendor/autoload.php';
(new App\Installer(dirname(__DIR__)))->dispatch();
$app = require __DIR__.'/../bootstrap/app.php';
$app->handleRequest(Illuminate\Http\Request::capture());
