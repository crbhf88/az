<?php
// Run as the PHP-FPM account, or as root on the supported www deployment.
if (PHP_SAPI!=='cli') exit(1);
function failInstall(string $message): never {
    fwrite(STDERR,$message."\n");
    exit(1);
}
$root=dirname(__DIR__);
$dir=$root.'/storage/app/desk-install';
if (is_file($root.'/.env') || is_file($dir.'/installed.lock') || is_file($dir.'/.env')) {
    failInstall('站点已配置，禁止重复初始化');
}
umask(0077);
$hint='请在当前站点项目根目录执行 sudo -u www php deploy/prepare-install.php';
if (function_exists('posix_geteuid') && posix_geteuid()===0) {
    $www=function_exists('posix_getpwnam') ? posix_getpwnam('www') : false;
    if (!$www || !$www['uid'] || !function_exists('chown') || !function_exists('chgrp') || !function_exists('posix_initgroups') ||
        !function_exists('posix_setgid') || !function_exists('posix_setuid')) failInstall($hint);
    // Older root runs could create all three directories with mode 0700.
    // Repair only these directories, never recursively change site files.
    if (!chdir($root)) failInstall('无法进入项目目录');
    foreach (['storage','app','desk-install'] as $part) {
        if (is_link($part) || (!is_dir($part) && !mkdir($part,0700)) || !chdir($part))
            failInstall('请检查 storage/app/desk-install 目录及软链接。'.$hint);
        if (fileowner('.')===0 && ($part==='desk-install' || (fileperms('.') & 0005)!==0005)) {
            if (!chgrp('.',$www['gid']) || !chown('.',$www['uid'])) failInstall('无法修复安装目录权限');
        }
    }
    if (!posix_initgroups('www',$www['gid']) || !posix_setgid($www['gid']) ||
        !posix_setuid($www['uid'])) failInstall($hint);
    clearstatcache();
}
if ((!is_dir($dir) && !@mkdir($dir,0700,true)) || !is_readable($dir) || !is_writable($dir) || !is_executable($dir))
    failInstall('无法访问 storage/app/desk-install。宝塔站点请用 root 运行 php deploy/prepare-install.php 修复权限');
if (!chmod($dir,0700)) failInstall('无法保护安装目录，请使用网站运行用户执行');
// Replace a stale root-owned ticket without opening or following the old file.
$token=bin2hex(random_bytes(24));
$tmp=$dir.'/.ticket-'.bin2hex(random_bytes(12));
if (file_put_contents($tmp,hash('sha256',$token),LOCK_EX)!==64 || fileowner($tmp)===0 || !rename($tmp,$dir.'/ticket')) {
    if (is_file($tmp)) unlink($tmp);
    failInstall('无法以网站用户身份写入安装口令。'.$hint);
}
echo "一次性安装口令（30 分钟内有效）\n".$token."\n";
