import json
import socket
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from agent import network
from deploy.gateway.gateway import config, wait_for_route


class NetworkTest(unittest.TestCase):
    def test_gateway_waits_for_up_and_successful_route(self):
        child = Mock()
        child.poll.return_value = None
        with patch('deploy.gateway.gateway.time.sleep'), \
             patch('deploy.gateway.gateway.Path.read_text', side_effect=[
                 FileNotFoundError(), '0x1090\n', '0x1091\n', '0x1091\n'
             ]) as flags, patch('deploy.gateway.gateway.sp.run') as route:
            route.side_effect = [SimpleNamespace(returncode=2), SimpleNamespace(returncode=0)]
            self.assertTrue(wait_for_route(child))
            self.assertEqual(flags.call_count, 4)
            self.assertEqual(route.call_count, 2)
            route.assert_called_with(['ip','route','replace','default','dev','deskTun','table','111'])

    def test_gateway_down_or_exited_never_ready(self):
        child = Mock()
        with patch('deploy.gateway.gateway.time.sleep'), \
             patch('deploy.gateway.gateway.Path.read_text', return_value='0x1090'), \
             patch('deploy.gateway.gateway.sp.run') as route:
            child.poll.return_value = None
            self.assertFalse(wait_for_route(child))
            child.poll.return_value = 1
            self.assertFalse(wait_for_route(child))
            route.assert_not_called()

    def test_internal_addresses_denied(self):
        for host in ['127.0.0.1','192.168.0.1','172.17.0.1','169.254.169.254',
                     '100.64.0.1','localhost','::1','224.0.0.1','2130706433']:
            with self.assertRaises((network.NetworkError, ValueError)):
                network.resolve(host)

    def test_mixed_dns_denied(self):
        with patch('socket.getaddrinfo',return_value=[(0,0,0,0,(ip,443)) for ip in ['1.1.1.1','10.0.0.2']]):
            with self.assertRaises(network.NetworkError):
                network.resolve('proxy.example')

    def test_api_pinning_and_no_command_line_secrets(self):
        data={'url':'https://provider.example/api?token=private','headers':{'Authorization':'hidden'},
              'method':'POST','body':'secret'}
        with patch.object(network,'resolve',return_value='1.1.1.1'), patch.object(network.sp,'run') as run:
            run.return_value=SimpleNamespace(stdout=b'{"ip":"1.2.3.4"}',returncode=0)
            result=network.fetch(data)
            self.assertEqual(json.loads(result['response'])['ip'],'1.2.3.4')
            self.assertIn(b'provider.example:443:1.1.1.1',run.call_args.kwargs['input'])
            self.assertNotIn('hidden',str(run.call_args.args))
            self.assertNotIn('private',str(run.call_args.args))
            self.assertNotIn('-L',run.call_args.args[0])
            self.assertIn('--globoff',run.call_args.args[0])

    def test_invalid_provider_request(self):
        for url in ['file:///tmp/a','http://127.0.0.1/path','https://abc:xx@provider.example',
                    'https://provider.example:3306','https://provider.example\\@127.0.0.1/']:
            with self.assertRaises((network.NetworkError,ValueError)):
                network.fetch({'url':url,'method':'GET','headers':[]})

    def test_no_direct_route(self):
        for protocol,udp in [('http',True),('socks5',True),('socks5',False)]:
            policy=config({'protocol':protocol,'udp':udp,'ip':'1.1.1.1','port':443})
            self.assertEqual(policy['route']['final'],'upstream')
            self.assertEqual(policy['dns']['servers'][0]['detour'],'upstream')
            self.assertEqual(len(policy['outbounds']),1)
            rules=policy['route']['rules']
            self.assertEqual(rules[0]['action'],'hijack-dns')
            self.assertEqual(any(r.get('network')=='udp' and r['action']=='reject' for r in rules),
                             protocol=='http' or not udp)

    def test_failure_reasons(self):
        endpoint={'host':'1.1.1.1','port':443,'protocol':'socks5'}
        for code,reason,expected in [(97,b'Failed to receive SOCKS response','握手'),
                                     (97,b'user was rejected','认证'),
                                     (7,b'cannot connect','端口')]:
            with patch.object(network.sp,'run',return_value=SimpleNamespace(
                    returncode=code,stderr=reason+b' secret',stdout=b'')) as run:
                with self.assertRaisesRegex(network.NetworkError,expected) as error:
                    network.probe(endpoint)
                self.assertNotIn('secret',str(error.exception))
                run.assert_called_once()

    def test_secondary_check_also_proxied(self):
        endpoint={'host':'1.1.1.1','port':443,'protocol':'http'}
        with patch.object(network,'request_curl',side_effect=['invalid','8.8.8.8']) as curl:
            self.assertEqual(network.probe(endpoint)['exit_ip'],'8.8.8.8')
            self.assertEqual(curl.call_count,2)
            for call,url in zip(curl.call_args_list,[network.CHECK,network.BACKUP]):
                options=dict(call.args[0])
                self.assertEqual(options['url'],url)
                self.assertEqual(options['proxy'],'http://1.1.1.1:443')
                self.assertEqual(options['noproxy'],'')

    def test_udp_unavailable(self):
        with patch.object(socket,'create_connection',side_effect=TimeoutError):
            self.assertFalse(network.udp_associate({'ip':'1.1.1.1','port':1080}))


if __name__=='__main__':
    unittest.main()
