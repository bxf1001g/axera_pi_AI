import 'dart:convert';
import 'dart:typed_data';

import '../models/actuator_gun.dart';
import '../models/bird_census.dart';
import '../models/discovered_gun.dart';
import '../models/gun_params.dart';
import '../models/pairing_payload.dart';
import '../models/vision_node.dart';
import '../models/wifi_network.dart';
import '../models/wifi_status.dart';
import 'http_thunder_api.dart';
import 'mqtt_command_link.dart';
import 'thunder_api.dart';

/// Remote mode. Status and commands use MQTT. Live video is WebRTC, not MJPEG.
class RemoteThunderApi implements ThunderApi {
  RemoteThunderApi({
    required String host,
    required int port,
    required String username,
    required String password,
    required String deviceUid,
  }) : _link = MqttCommandLink(
          host: host,
          port: port,
          username: username,
          password: password,
          deviceUid: deviceUid,
        );

  final MqttCommandLink _link;

  Future<Map<String, dynamic>> _cmd(
    String cmd, [
    Map<String, dynamic>? args,
    Duration? timeout,
  ]) {
    return _link.command(
      cmd,
      args: args,
      timeout: timeout ?? const Duration(seconds: 8),
    );
  }

  Never _localOnly() {
    throw ThunderApiException(
      'That step only works on Thunder Wi-Fi or the farm network.',
    );
  }

  ActuatorGun _gun(Map<String, dynamic> json) {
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
  String get connectionLabel => 'Remote 4G';

  @override
  String getCameraStreamUrl(int camIndex) => 'webrtc://mock/$camIndex';

  @override
  Future<CubiePing> pingCubie({Duration? timeout}) async {
    try {
      final health = await _link.command(
        'health',
        timeout: timeout ?? const Duration(seconds: 8),
      );
      return CubiePing(
        ok: true,
        visionId: health['vision_id'] as String?,
      );
    } catch (e) {
      return CubiePing(ok: false, error: e.toString());
    }
  }

  @override
  Future<DashboardStatus> getDashboardStatus() async {
    final res = await _cmd('status');
    Map<String, dynamic> eventsRes = const {};
    try {
      eventsRes = await _cmd('events', {'limit': 50});
    } catch (_) {}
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

  Future<Map<String, dynamic>> cellularState() {
    return _cmd('cellular');
  }

  @override
  Future<void> setArmed(bool armed) async {
    await _cmd('arm', {'v': armed});
  }

  @override
  Future<void> emergencyStop() async {
    await _cmd('stop');
  }

  @override
  Future<TimedFire> timedFire() async {
    return TimedFire.fromJson(await _cmd('timer'));
  }

  @override
  Future<TimedFire> setTimedFire({
    int? intervalMin,
    String? gunId,
    bool? hold,
  }) async {
    final args = <String, dynamic>{};
    if (intervalMin != null) args['interval_min'] = intervalMin;
    if (gunId != null) args['gun_id'] = gunId;
    if (hold != null) args['hold'] = hold;
    return TimedFire.fromJson(await _cmd('timer', args));
  }

  @override
  Future<void> manualFire({String? gunId}) async {
    var id = gunId;
    if (id == null || id.isEmpty) {
      final guns = await listGuns();
      if (guns.isEmpty) {
        throw ThunderApiException('No guns paired');
      }
      id = guns.first.id;
    }
    await _cmd(
      'test_fire',
      {'gun_id': id},
      const Duration(seconds: 25),
    );
  }

  @override
  Future<void> nudgeCamera({required double pan, required double tilt}) async {
    await _cmd('ptz', {'pan': pan, 'tilt': tilt});
  }

  @override
  Future<void> setCameraSweep({
    required int dwellSec,
    required bool motionTrack,
    bool targetSmallBirds = false,
    String smallBirdsSensitivity = 'medium',
  }) async {
    await _cmd('sweep', {
      'dwell_sec': dwellSec,
      'motion_track': motionTrack,
      'target_small_birds': targetSmallBirds,
      'small_birds_sensitivity': smallBirdsSensitivity,
    });
  }

  @override
  Future<List<ActuatorGun>> listGuns() async {
    final res = await _cmd('guns');
    final guns = res['guns'] as List<dynamic>? ?? [];
    return guns
        .whereType<Map>()
        .map((g) => _gun(Map<String, dynamic>.from(g)))
        .toList();
  }

  @override
  Future<BirdCensus> getBirdCensus() async {
    final res = await _cmd('counts');
    return BirdCensus.fromJson(res);
  }

  static final _captureNameOk = RegExp(r'^[A-Za-z0-9._-]+$');

  @override
  Future<List<BirdCapture>> listCaptures({String? day, int limit = 60}) async {
    final res = await _cmd(
      'captures',
      {
        'limit': limit,
        if (day != null && day.isNotEmpty) 'day': day,
      },
      const Duration(seconds: 15),
    );
    final list = res['captures'] as List<dynamic>? ?? [];
    return list
        .whereType<Map>()
        .map((item) => BirdCapture.fromJson(Map<String, dynamic>.from(item)))
        .toList();
  }

  @override
  Future<Uint8List> fetchCaptureBytes(String filename) async {
    if (!_captureNameOk.hasMatch(filename)) {
      throw ThunderApiException('Invalid photo name.');
    }
    final res = await _cmd(
      'capture',
      {'file': filename},
      const Duration(seconds: 20),
    );
    final encoded = res['jpeg_b64'] as String? ?? '';
    if (encoded.isEmpty) {
      throw ThunderApiException('Photo not available.');
    }
    return Uint8List.fromList(base64Decode(encoded));
  }

  @override
  Future<List<DiscoveredGun>> discoverGuns() async => const [];

  @override
  Future<bool> validatePairing(PairingPayload payload, String secret) {
    _localOnly();
  }

  @override
  Future<VisionNode> completePairing(
    PairingPayload payload,
    String operatorName,
  ) {
    _localOnly();
  }

  @override
  Future<VisionNode> linkVisionNode(PairingPayload payload) {
    _localOnly();
  }

  @override
  Future<ActuatorGun> addGun(PairingPayload payload) {
    return pairGunById(payload.id, manual: true);
  }

  @override
  Future<ActuatorGun> pairGunById(
    String gunId, {
    int? slot,
    bool manual = false,
  }) async {
    final res = await _cmd('pair', {
      'gun_id': gunId.toUpperCase(),
      if (slot != null) 'slot': slot,
      if (manual) 'manual': true,
    }, const Duration(seconds: 25));
    final id = (res['gun_id'] as String?) ?? gunId.toUpperCase();
    final rawSlot = res['slot'];
    return ActuatorGun(
      id: id,
      slot: rawSlot is num ? rawSlot.toInt() : slot,
    );
  }

  @override
  Future<void> removeGun(String gunId) async {
    await _cmd('gun_remove', {'gun_id': gunId});
  }

  @override
  Future<GunParams> getGunParams(String gunId) async {
    final guns = await listGuns();
    return guns
        .firstWhere(
          (g) => g.id.toUpperCase() == gunId.toUpperCase(),
          orElse: () => throw ThunderApiException('Gun not found'),
        )
        .params;
  }

  @override
  Future<void> setGunParams(String gunId, GunParams params) async {
    await _cmd('gun_params', {'gun_id': gunId, ...params.toMap()});
  }

  @override
  Future<void> lockGun(String gunId) async {
    await _cmd('gun_lock', {'gun_id': gunId});
  }

  @override
  Future<void> unlockGun(String gunId) async {
    await _cmd('gun_unlock', {'gun_id': gunId});
  }

  @override
  Future<String> testFire(String gunId) async {
    final res = await _cmd('test_fire', {'gun_id': gunId});
    return res['message'] as String? ?? 'Test sent';
  }

  @override
  Future<List<WifiNetwork>> scanWifi({bool rescan = true}) {
    _localOnly();
  }

  @override
  Future<WifiJoinAccepted> connectWifi(String ssid, String password) {
    _localOnly();
  }

  @override
  Future<WifiStatus> wifiStatus() async => const WifiStatus();

  @override
  Future<bool> forgetWifi() {
    _localOnly();
  }
}
