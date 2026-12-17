import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../models/actuator_gun.dart';
import '../models/bird_census.dart';
import '../models/discovered_gun.dart';
import '../models/gun_params.dart';
import '../models/pairing_payload.dart';
import '../models/vision_node.dart';
import '../models/wifi_network.dart';
import '../models/wifi_status.dart';
import '../storage/session_store.dart';
import 'cubie_endpoint.dart';
import 'thunder_api.dart';

class ThunderApiException implements Exception {
  ThunderApiException(this.message, {this.statusCode});
  final String message;
  final int? statusCode;
  @override
  String toString() => message;
}

/// Live vision node client — implements `docs/VISION_API.md`.
class HttpThunderApi implements ThunderApi {
  HttpThunderApi({
    required this.baseUrl,
    this.sessionToken,
    this.onSessionToken,
    http.Client? client,
  }) : _client = client ?? http.Client();

  final String baseUrl;
  String? sessionToken;
  final void Function(String token)? onSessionToken;
  final http.Client _client;

  DateTime? _lastUnreachableLog;
  String? _lastUnreachableKey;
  String? _pairTicket;

  static const _getTimeout = Duration(seconds: 12);
  static const _postTimeout = Duration(seconds: 25);
  static const _pingTimeout = Duration(seconds: 4);

  Future<bool>? _restoreInFlight;

  Uri _uri(String path, [Map<String, String>? query]) {
    if (!allowsCubieBaseUrl(baseUrl)) {
      throw ThunderApiException(
        'The device address must be on the local network.',
      );
    }
    final base =
        baseUrl.endsWith('/') ? baseUrl.substring(0, baseUrl.length - 1) : baseUrl;
    return Uri.parse('$base$path').replace(queryParameters: query);
  }

  Map<String, String> _headers({bool auth = true}) {
    final h = <String, String>{'Content-Type': 'application/json'};
    if (auth && sessionToken != null && sessionToken!.isNotEmpty) {
      h['Authorization'] = 'Bearer $sessionToken';
    }
    return h;
  }

  void _logUnreachable(String method, Uri uri, Object e) {
    final key = '$method $uri';
    final now = DateTime.now();
    if (_lastUnreachableKey == key &&
        _lastUnreachableLog != null &&
        now.difference(_lastUnreachableLog!) < const Duration(seconds: 15)) {
      return;
    }
    _lastUnreachableKey = key;
    _lastUnreachableLog = now;
    debugPrint('Thunder $method $uri unreachable: $e');
  }

  Future<Map<String, dynamic>> _json(
    String method,
    String path, {
    Map<String, String>? query,
    Map<String, dynamic>? body,
    bool auth = true,
    bool retryAuth = true,
  }) async {
    if (auth) {
      await _ensureToken();
    }
    try {
      return await _jsonOnce(
        method,
        path,
        query: query,
        body: body,
        auth: auth,
      );
    } on ThunderApiException catch (e) {
      if (e.statusCode == 401 && auth && retryAuth) {
        sessionToken = null;
        final restored = await _restoreSession();
        if (restored) {
          return _jsonOnce(
            method,
            path,
            query: query,
            body: body,
            auth: auth,
          );
        }
        throw ThunderApiException(
          'unauthorized',
          statusCode: 401,
        );
      }
      rethrow;
    }
  }

  Future<void> _ensureToken() async {
    if (sessionToken != null && sessionToken!.isNotEmpty) return;
    final stored = await SessionStore.load();
    if (stored.sessionToken != null && stored.sessionToken!.isNotEmpty) {
      sessionToken = stored.sessionToken;
    }
  }

  Future<bool> _restoreSession() {
    return _restoreInFlight ??= () async {
      try {
        var stored = await SessionStore.load();
        var visionId = stored.visionId;
        if (visionId.isEmpty) {
          try {
            final device = await _jsonOnce(
              'GET',
              '/api/device',
              auth: false,
            );
            visionId = (device['vision_id'] as String?) ?? '';
          } catch (_) {}
        }
        if (stored.secret.isEmpty || visionId.isEmpty) return false;
        final payload = PairingPayload(
          version: 1,
          type: 'vision',
          id: visionId,
        );
        try {
          final ok = await validatePairing(payload, stored.secret);
          if (!ok) return false;
        } on ThunderApiException {
          return false;
        }
        await completePairing(
          payload,
          stored.operatorName.isEmpty ? 'Operator' : stored.operatorName,
        );
        return sessionToken != null && sessionToken!.isNotEmpty;
      } catch (_) {
        return false;
      } finally {
        _restoreInFlight = null;
      }
    }();
  }

  Future<Map<String, dynamic>> _jsonOnce(
    String method,
    String path, {
    Map<String, String>? query,
    Map<String, dynamic>? body,
    bool auth = true,
    Duration? timeout,
  }) async {
    final uri = _uri(path, query);
    final wait = timeout ?? (method == 'GET' ? _getTimeout : _postTimeout);
    late http.Response res;
    try {
      switch (method) {
        case 'GET':
          res = await _client
              .get(uri, headers: _headers(auth: auth))
              .timeout(wait);
          break;
        case 'POST':
          res = await _client
              .post(
                uri,
                headers: _headers(auth: auth),
                body: body == null ? null : jsonEncode(body),
              )
              .timeout(wait);
          break;
        case 'DELETE':
          res = await _client
              .delete(uri, headers: _headers(auth: auth))
              .timeout(wait);
          break;
        default:
          throw ArgumentError('Unsupported method $method');
      }
    } on TimeoutException {
      _logUnreachable(method, uri, 'timed out');
      throw ThunderApiException('Cannot reach the device at $uri (timed out).');
    } on SocketException catch (e) {
      _logUnreachable(method, uri, e);
      throw ThunderApiException('Cannot reach the device at $uri (${e.message}).');
    } on http.ClientException catch (e) {
      _logUnreachable(method, uri, e);
      throw ThunderApiException('Cannot reach the device at $uri ($e).');
    }
    Map<String, dynamic> decoded = {};
    if (res.body.isNotEmpty) {
      try {
        final raw = jsonDecode(res.body);
        if (raw is Map<String, dynamic>) decoded = raw;
      } catch (_) {}
    }
    if (res.statusCode >= 400) {
      final err = decoded['error'] ?? res.body;
      debugPrint('Thunder $method $uri HTTP ${res.statusCode}: $err');
      throw ThunderApiException('$err', statusCode: res.statusCode);
    }
    return decoded;
  }

  ActuatorGun _gunFromApi(Map<String, dynamic> json) {
    final rawParams = json['params'];
    final paramsMap = rawParams is Map
        ? Map<String, int>.from(
            rawParams.map(
              (k, v) => MapEntry(k.toString(), (v as num).toInt()),
            ),
          )
        : <String, int>{};
    final locked = json['locked'] as bool? ?? false;
    final tested = json['tested'] as bool? ?? false;
    return ActuatorGun(
      id: json['id'] as String,
      slot: json['slot'] is num ? (json['slot'] as num).toInt() : null,
      params: GunParams.fromMap(paramsMap),
      locked: locked,
      tested: tested,
      status: locked
          ? GunStatus.locked
          : (tested ? GunStatus.ready : GunStatus.pending),
    );
  }

  @override
  Future<bool> validatePairing(PairingPayload payload, String secret) async {
    final res = await _json(
      'POST',
      '/api/pair/validate',
      body: {
        'vision_id': payload.id,
        'pairing_code': secret.trim(),
      },
      auth: false,
    );
    final ticket = res['pair_ticket'] as String?;
    _pairTicket = ticket != null && ticket.isNotEmpty ? ticket : null;
    return res['ok'] == true;
  }

  @override
  Future<VisionNode> completePairing(
    PairingPayload payload,
    String operatorName,
  ) async {
    final res = await _json(
      'POST',
      '/api/pair/complete',
      body: {
        'vision_id': payload.id,
        'operator_name':
            operatorName.trim().isEmpty ? 'Operator' : operatorName.trim(),
        if (_pairTicket != null && _pairTicket!.isNotEmpty)
          'pair_ticket': _pairTicket,
      },
      auth: false,
    );
    _pairTicket = null;
    final token = res['session_token'] as String?;
    if (token != null && token.isNotEmpty) {
      sessionToken = token;
      onSessionToken?.call(token);
    }
    final vision = res['vision'] as Map<String, dynamic>;
    return VisionNode(
      id: vision['id'] as String,
      model: vision['model'] as String? ?? 'ThunderXe1',
      cameraCount: vision['camera_count'] as int? ?? 2,
      linked: true,
    );
  }

  @override
  Future<VisionNode> linkVisionNode(PairingPayload payload) async {
    return completePairing(payload, 'Operator');
  }

  @override
  Future<List<DiscoveredGun>> discoverGuns() async {
    final res = await _json('GET', '/api/guns/discovered');
    final list = res['guns'] as List<dynamic>? ?? [];
    return list
        .map((e) => DiscoveredGun.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  @override
  Future<List<ActuatorGun>> listGuns() async {
    final res = await _json('GET', '/api/guns');
    final list = res['guns'] as List<dynamic>? ?? [];
    return list.map((e) => _gunFromApi(e as Map<String, dynamic>)).toList();
  }

  @override
  Future<ActuatorGun> addGun(PairingPayload payload) async {
    return pairGunById(payload.id);
  }

  @override
  Future<ActuatorGun> pairGunById(
    String gunId, {
    int? slot,
    bool manual = false,
  }) async {
    final res = await _json(
      'POST',
      '/api/guns/pair',
      body: {
        'gun_id': gunId.toUpperCase(),
        if (slot != null) 'slot': slot,
        if (manual) 'manual': true,
      },
    );
    final id = res['gun_id'] as String;
    final guns = await listGuns();
    return guns.firstWhere(
      (g) => g.id == id,
      orElse: () => ActuatorGun(id: id),
    );
  }

  @override
  Future<void> removeGun(String gunId) async {
    await _json('DELETE', '/api/guns/${gunId.toUpperCase()}');
  }

  @override
  Future<GunParams> getGunParams(String gunId) async {
    final guns = await listGuns();
    return guns.firstWhere((g) => g.id == gunId).params;
  }

  @override
  Future<void> setGunParams(String gunId, GunParams params) async {
    try {
      await _json(
        'POST',
        '/api/guns/${gunId.toUpperCase()}/params',
        body: params.toMap(),
      );
    } on ThunderApiException catch (e) {
      // Cubie writes guns.json before LoRa PARAM. Makerfabs firmware ACKs
      // FIRE/TEST only, so PARAM always times out — timings still apply on fire.
      final low = e.message.toLowerCase();
      if (low.contains('lora_param_failed') || low.contains('no lora ack')) {
        return;
      }
      rethrow;
    }
  }

  @override
  Future<void> lockGun(String gunId) async {
    await _json('POST', '/api/guns/${gunId.toUpperCase()}/lock');
  }

  @override
  Future<void> unlockGun(String gunId) async {
    await _json('POST', '/api/guns/${gunId.toUpperCase()}/unlock');
  }

  @override
  Future<String> testFire(String gunId) async {
    final res =
        await _json('POST', '/api/guns/${gunId.toUpperCase()}/test-fire');
    return res['message'] as String? ?? 'Test fire sent';
  }

  @override
  String getCameraStreamUrl(int camIndex) {
    return '${_uri('/stream').toString()}?cam=$camIndex';
  }

  @override
  Future<DashboardStatus> getDashboardStatus() async {
    final res = await _json('GET', '/api/status');
    final eventsRes =
        await _json('GET', '/api/events', query: {'limit': '50'});
    final events = (eventsRes['events'] as List<dynamic>? ?? [])
        .map((e) => e.toString())
        .toList();
    final net = res['network'] as Map<String, dynamic>?;
    final sweep = res['sweep'] as Map<String, dynamic>?;
    final lease = res['lease'] as Map<String, dynamic>?;
    return DashboardStatus(
      armed: res['armed'] as bool? ?? false,
      fps: (res['fps'] as num?)?.toDouble() ?? 0,
      detections: res['detections'] as int? ?? 0,
      birdsToday: (res['birds_today'] as num?)?.toInt() ?? 0,
      lastFireAgeSec: (res['last_fire_age_sec'] as num?)?.toDouble(),
      cooldownOk: res['cooldown_ok'] as bool? ?? true,
      cameraOk: res['camera_ok'] as bool? ?? false,
      events: events,
      staConnected: net?['sta_connected'] as bool? ?? false,
      staSsid: net?['sta_ssid'] as String?,
      staIp: net?['sta_ip'] as String?,
      staState: net?['sta_state'] as String?,
      apActive: net?['ap_active'] as bool? ?? true,
      sweepDwellSec: (sweep?['dwell_sec'] as num?)?.toInt() ?? 20,
      motionTrack: sweep?['motion_track'] as bool? ?? true,
      targetSmallBirds: sweep?['target_small_birds'] as bool? ?? false,
      smallBirdsSensitivity:
          (sweep?['small_birds_sensitivity'] as String?) ?? 'medium',
      sweepState: sweep?['state'] as String? ?? 'off',
      detectionHeld: sweep?['detection_held'] as bool? ?? false,
      sweepError: sweep?['error'] as String?,
      socTempC: (res['soc_temp_c'] as num?)?.toDouble(),
      thermalState: res['thermal_state'] as String?,
      leaseStatus: lease?['status']?.toString(),
      leaseAllowFire: lease?['allow_fire'] as bool? ?? true,
      leaseCommercialMode:
          (lease?['commercial_mode']?.toString() ?? 'rental').toLowerCase(),
    );
  }

  @override
  Future<void> setCameraSweep({
    required int dwellSec,
    required bool motionTrack,
    bool targetSmallBirds = false,
    String smallBirdsSensitivity = 'medium',
  }) async {
    await _json('POST', '/api/camera/sweep', body: {
      'dwell_sec': dwellSec,
      'motion_track': motionTrack,
      'target_small_birds': targetSmallBirds,
      'small_birds_sensitivity': smallBirdsSensitivity,
    });
  }

  @override
  Future<void> nudgeCamera({required double pan, required double tilt}) async {
    await _json('POST', '/api/camera/ptz', body: {
      'pan': pan,
      'tilt': tilt,
    });
  }

  @override
  Future<void> setArmed(bool armed) async {
    await _json('POST', '/api/arm', body: {'v': armed});
  }

  @override
  Future<void> manualFire({String? gunId}) async {
    if (gunId != null) {
      await testFire(gunId);
      return;
    }
    final guns = await listGuns();
    if (guns.isEmpty) throw ThunderApiException('No guns paired');
    await testFire(guns.first.id);
  }

  @override
  Future<void> emergencyStop() async {
    await _json('POST', '/api/stop');
  }

  @override
  Future<TimedFire> timedFire() async {
    return TimedFire.fromJson(await _json('GET', '/api/timer-fire'));
  }

  @override
  Future<TimedFire> setTimedFire({
    int? intervalMin,
    String? gunId,
    bool? hold,
  }) async {
    final body = <String, dynamic>{};
    if (intervalMin != null) body['interval_min'] = intervalMin;
    if (gunId != null) body['gun_id'] = gunId;
    if (hold != null) body['hold'] = hold;
    return TimedFire.fromJson(await _json('POST', '/api/timer-fire', body: body));
  }

  @override
  Future<List<WifiNetwork>> scanWifi({bool rescan = true}) async {
    try {
      final res = await _json(
        'GET',
        '/api/wifi/scan',
        query: {'rescan': rescan ? '1' : '0'},
      );
      final list = res['networks'] as List<dynamic>? ?? [];
      return list
          .map((e) => WifiNetwork.fromJson(e as Map<String, dynamic>))
          .where((n) => n.ssid.isNotEmpty)
          .toList();
    } on ThunderApiException catch (e) {
      if (e.statusCode == 503) {
        throw WifiManualEntryNeeded(e.message);
      }
      rethrow;
    }
  }

  @override
  Future<WifiJoinAccepted> connectWifi(String ssid, String password) async {
    final res = await _json(
      'POST',
      '/api/wifi/connect',
      body: {'ssid': ssid.trim(), 'password': password},
    );
    return WifiJoinAccepted.fromJson(res);
  }

  @override
  Future<WifiStatus> wifiStatus() async {
    final res = await _json('GET', '/api/wifi/status');
    return WifiStatus.fromJson(res);
  }

  @override
  Future<bool> forgetWifi() async {
    final res = await _json('DELETE', '/api/wifi/sta');
    return res['ap_restored'] as bool? ?? true;
  }

  @override
  Future<BirdCensus> getBirdCensus() async {
    final res = await _json('GET', '/api/counts');
    return BirdCensus.fromJson(res);
  }

  @override
  Future<List<BirdCapture>> listCaptures({String? day, int limit = 60}) async {
    final query = {'limit': '$limit'};
    if (day != null && day.isNotEmpty) query['day'] = day;
    final res = await _json('GET', '/api/captures', query: query);
    final list = res['captures'] as List<dynamic>? ?? [];
    return list
        .whereType<Map<String, dynamic>>()
        .map(BirdCapture.fromJson)
        .toList();
  }

  static final _captureNameOk = RegExp(r'^[A-Za-z0-9._-]+$');

  @override
  Future<Uint8List> fetchCaptureBytes(String filename) async {
    if (!_captureNameOk.hasMatch(filename)) {
      throw ThunderApiException('Invalid photo name.');
    }
    await _ensureToken();
    final uri = _uri('/api/captures/$filename');
    late http.Response res;
    try {
      res = await _client
          .get(uri, headers: _headers())
          .timeout(const Duration(seconds: 20));
    } on TimeoutException {
      _logUnreachable('GET', uri, 'photo timed out');
      throw ThunderApiException('Photo download timed out.');
    } on SocketException catch (e) {
      _logUnreachable('GET', uri, e);
      throw ThunderApiException('Cannot reach the device (${e.message}).');
    } on http.ClientException catch (e) {
      _logUnreachable('GET', uri, e);
      throw ThunderApiException('Cannot reach the device ($e).');
    }
    if (res.statusCode >= 400) {
      throw ThunderApiException(
        'Photo not available (HTTP ${res.statusCode}).',
        statusCode: res.statusCode,
      );
    }
    return res.bodyBytes;
  }

  @override
  String get connectionLabel => baseUrl;

  @override
  Future<CubiePing> pingCubie({Duration? timeout}) async {
    final wait = timeout ?? _pingTimeout;
    try {
      final res = await _jsonOnce(
        'GET',
        '/api/device',
        auth: false,
        timeout: wait,
      );
      return CubiePing(
        ok: true,
        visionId: res['vision_id'] as String?,
        model: res['model'] as String?,
      );
    } catch (e) {
      try {
        final res = await _jsonOnce(
          'GET',
          '/api/health',
          auth: false,
          timeout: wait,
        );
        return CubiePing(
          ok: true,
          visionId: res['vision_id'] as String?,
          model: res['model'] as String?,
        );
      } catch (e2) {
        return CubiePing(ok: false, error: e2.toString());
      }
    }
  }
}
