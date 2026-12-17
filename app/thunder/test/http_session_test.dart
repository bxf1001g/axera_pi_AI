import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:axonyx_thunder/models/gun_params.dart';
import 'package:axonyx_thunder/services/api_errors.dart';
import 'package:axonyx_thunder/services/http_thunder_api.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('cubieUserMessage maps LoRa ACK and unauthorized', () {
    expect(
      cubieUserMessage('lora_param_failed: No LoRa ACK from the Makerfabs gun'),
      'No guns are connected.',
    );
    expect(cubieUserMessage('unauthorized'), contains('session expired'));
    expect(
      cubieUserMessage('ClientException: Software caused connection abort'),
      contains('axonyx'),
    );
    expect(
      cubieUserMessage(
        "Cannot reach the device at http://radxa-cubie-a7s.local:8080/api/guns "
        "(Failed host lookup: 'radxa-cubie-a7s.local').",
      ),
      isNot(contains('radxa-cubie')),
    );
    expect(
      cubieUserMessage(
        "Cannot reach the device at http://radxa-cubie-a7s.local:8080/api/guns "
        "(Failed host lookup: 'radxa-cubie-a7s.local').",
      ),
      isNot(contains('/api/')),
    );
    expect(
      cubieUserMessage('SX1262 TX did not complete'),
      'The device could not reach the gun. Try again in a moment.',
    );
    expect(
      cubieUserMessage('Saved on Cubie. Gun firmware does not ACK PARAM'),
      isNot(contains('Cubie')),
    );
    expect(
      cubieUserMessage('<urlopen error timed out>', camera: true),
      'The camera is not responding. Check that it is plugged into the device.',
    );
    expect(
      hideOnDashboardWhenOnline(
        "Cannot reach the device at http://radxa-cubie-a7s.local:8080/api/guns "
        "(Failed host lookup: 'radxa-cubie-a7s.local').",
      ),
      isTrue,
    );
  });

  test('pingCubie uses unauthenticated /api/device', () async {
    SharedPreferences.setMockInitialValues({});
    final client = MockClient((request) async {
      expect(request.method, 'GET');
      expect(request.url.path, '/api/device');
      expect(request.headers['Authorization'], isNull);
      return http.Response(
        jsonEncode({'vision_id': 'VN-34DCEAE0', 'model': 'ThunderXe1'}),
        200,
      );
    });
    final api = HttpThunderApi(
      baseUrl: 'http://192.168.4.1:8080',
      client: client,
    );
    final ping = await api.pingCubie();
    expect(ping.ok, isTrue);
    expect(ping.visionId, 'VN-34DCEAE0');
    expect(ping.model, 'ThunderXe1');
  });

  test('401 on guns list re-pairs then retries', () async {
    SharedPreferences.setMockInitialValues({
      'pairing_secret': '59Z8-8EBX',
      'vision_node': jsonEncode({
        'id': 'VN-34DCEAE0',
        'model': 'ThunderXe1',
        'cameraCount': 2,
        'linked': true,
      }),
      'operator_name': 'Raj',
    });

    var calls = 0;
    final client = MockClient((request) async {
      calls++;
      if (request.url.path == '/api/guns' &&
          (request.headers['Authorization'] ?? '').isEmpty) {
        return http.Response(jsonEncode({'error': 'unauthorized'}), 401);
      }
      if (request.url.path == '/api/pair/validate') {
        return http.Response(
          jsonEncode({'ok': true, 'pair_ticket': 'ticket-1'}),
          200,
        );
      }
      if (request.url.path == '/api/pair/complete') {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        expect(body['pair_ticket'], 'ticket-1');
        return http.Response(
          jsonEncode({
            'session_token': 'new-token',
            'vision': {
              'id': 'VN-34DCEAE0',
              'model': 'ThunderXe1',
              'camera_count': 2,
            },
          }),
          200,
        );
      }
      if (request.url.path == '/api/guns' &&
          request.headers['Authorization'] == 'Bearer new-token') {
        return http.Response(
          jsonEncode({
            'guns': [
              {
                'id': 'GN-9E1DAD82',
                'slot': 0,
                'locked': false,
                'tested': false,
                'params': {'pf': 5000, 'gf': 450},
              }
            ],
          }),
          200,
        );
      }
      return http.Response('unexpected ${request.url}', 500);
    });

    final api = HttpThunderApi(
      baseUrl: 'http://192.168.4.1:8080',
      client: client,
    );
    final guns = await api.listGuns();
    expect(guns, hasLength(1));
    expect(guns.first.id, 'GN-9E1DAD82');
    expect(calls, greaterThanOrEqualTo(3));
  });

  test('setGunParams succeeds when Cubie saved but PARAM was not ACKed', () async {
    SharedPreferences.setMockInitialValues({});
    final client = MockClient((request) async {
      expect(request.url.path, '/api/guns/GN-9E1DAD82/params');
      return http.Response(
        jsonEncode({
          'error':
              'lora_param_failed: No LoRa ACK from the Makerfabs gun. Cubie SX1262 is up, but the gun did not answer.',
        }),
        500,
      );
    });
    final api = HttpThunderApi(
      baseUrl: 'http://192.168.4.1:8080',
      client: client,
    );
    await api.setGunParams('GN-9E1DAD82', const GunParams(gg: 25));
  });

  test('bird census and captures use session auth and day filter', () async {
    SharedPreferences.setMockInitialValues({});
    final client = MockClient((request) async {
      expect(request.headers['Authorization'], 'Bearer tok');
      if (request.url.path == '/api/counts') {
        return http.Response(
          jsonEncode({
            'birds_today': 53,
            'fires_today': 20,
            'snapshots_today': 53,
            'history': [
              {'day': '2026-09-12', 'birds': 53, 'fires': 20},
            ],
          }),
          200,
        );
      }
      if (request.url.path == '/api/captures') {
        expect(request.url.queryParameters['day'], '2026-09-12');
        return http.Response(
          jsonEncode({
            'captures': [
              {
                'file': 'bird_20260912_032845.jpg',
                'track_id': 1116,
                'conf': 0.37,
                'ts': '2026-09-12T03:28:45',
                'day': '2026-09-12',
              },
            ],
          }),
          200,
        );
      }
      return http.Response('unexpected ${request.url}', 500);
    });
    final api = HttpThunderApi(
      baseUrl: 'http://192.168.4.1:8080',
      sessionToken: 'tok',
      client: client,
    );
    final census = await api.getBirdCensus();
    expect(census.birdsToday, 53);
    final captures = await api.listCaptures(day: '2026-09-12');
    expect(captures, hasLength(1));
    expect(captures.first.hasPhoto, isTrue);
  });

  test('fetchCaptureBytes rejects path traversal without HTTP', () async {
    SharedPreferences.setMockInitialValues({});
    var calls = 0;
    final client = MockClient((request) async {
      calls++;
      return http.Response('x', 200);
    });
    final api = HttpThunderApi(
      baseUrl: 'http://192.168.4.1:8080',
      sessionToken: 'tok',
      client: client,
    );
    await expectLater(
      api.fetchCaptureBytes('../../etc/passwd'),
      throwsA(isA<Exception>()),
    );
    expect(calls, 0);
  });
}
