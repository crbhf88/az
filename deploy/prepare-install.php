<?php
// Run locally as the PHP-FPM account after installing dependencies.
if (PHP_SAPI!=='cli') exit(1);
$root=dirname(__DIR__);
$dir=$root.'/storage/app/desk-install';
if (is_file($root.'/.env') || is_file($dir.'/installed.lock') || is_file($dir.'/.env')) {
    fwrite(STDERR,"站点已配置，禁止重复初始化\n");
    exit(1);
}
umask(0077);
if (!is_dir($dir) && !mkdir($dir,0700,true)) exit(1);
$token=bin2hex(random_bytes(24));
if (!file_put_contents($dir.'/ticket',hash('sha256',$token),LOCK_EX)) exit(1);
echo "一次性安装口令（30 分钟内有效）\n".$token."\n";
