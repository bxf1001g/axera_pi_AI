import 'dart:async';
import 'dart:math';
import 'dart:typed_data';

import '../models/actuator_gun.dart';
import '../models/bird_census.dart';
import '../models/gun_params.dart';
import '../models/discovered_gun.dart';
import '../models/pairing_payload.dart';
import '../models/vision_node.dart';
import '../models/wifi_network.dart';
import '../models/wifi_status.dart';
import 'thunder_api.dart';

/// Mock backend for frontend development. Demo secret: TXE1-7K2M
class MockThunderApi implements ThunderApi {
  static const demoSecret = 'TXE1-7K2M';

  final _guns = <String, ActuatorGun>{};
  VisionNode? _vision;
  bool _armed = false;
  final _events = <String>[];
  final _rng = Random();
  DateTime? _lastFire;
  String? _wifiSsid;
  DateTime? _wifiJoinStarted;
  int _sweepDwellSec = 20;
  bool _motionTrack = true;
  bool _targetSmallBirds = false;
  String _smallBirdsSensitivity = 'medium';
  String _sweepState = 'watching';
  int _timerMin = 0;
  bool _timerHold = false;

  void _log(String msg) {
    final ts = DateTime.now();
    final hh = ts.hour.toString().padLeft(2, '0');
    final mm = ts.minute.toString().padLeft(2, '0');
    final ss = ts.second.toString().padLeft(2, '0');
    _events.insert(0, '[$hh:$mm:$ss] $msg');
    if (_events.length > 50) _events.removeLast();
  }

  @override
  Future<bool> validatePairing(PairingPayload payload, String secret) async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    return secret.trim().toUpperCase() == demoSecret;
  }

  @override
  Future<VisionNode> completePairing(PairingPayload payload, String operatorName) async {
    return linkVisionNode(payload);
  }

  @override
  Future<VisionNode> linkVisionNode(PairingPayload payload) async {
    await Future<void>.delayed(const Duration(milliseconds: 600));
    _vision = VisionNode(
      id: payload.id,
      model: payload.model ?? 'ThunderXe1',
      cameraCount: 2,
      linked: true,
    );
    _log('Thunder device ${payload.id} linked');
    return _vision!;
  }

  @override
  Future<List<DiscoveredGun>> discoverGuns() async {
    await Future<void>.delayed(const Duration(milliseconds: 400));
    return [
      const DiscoveredGun(id: 'GN-0042B1A2', rssi: -62, lastSeenSec: 1),
      const DiscoveredGun(id: 'GN-00A91F3C', rssi: -71, lastSeenSec: 4),
    ];
  }

  @override
  Future<List<ActuatorGun>> listGuns() async {
    await Future<void>.delayed(const Duration(milliseconds: 150));
    return _guns.values.toList();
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
    final id = gunId.toUpperCase();
    await Future<void>.delayed(const Duration(milliseconds: 300));
    if (_guns.containsKey(id)) {
      throw StateError('Gun $id already registered');
    }
    if (_guns.length >= 8) {
      throw StateError('Maximum 8 guns per device');
    }
    final gun = ActuatorGun(id: id, slot: slot);
    _guns[id] = gun;
    _log('Gun $id added');
    return gun;
  }

  @override
  Future<void> removeGun(String gunId) async {
    _guns.remove(gunId);
    _log('Gun $gunId removed');
  }

  @override
  Future<GunParams> getGunParams(String gunId) async {
    return _guns[gunId]?.params ?? const GunParams();
  }

  @override
  Future<void> setGunParams(String gunId, GunParams params) async {
    final gun = _guns[gunId];
    if (gun == null) return;
    if (gun.locked) throw StateError('Gun $gunId is locked');
    _guns[gunId] = gun.copyWith(params: params);
    _log('Params updated for $gunId');
  }

  @override
  Future<void> lockGun(String gunId) async {
    final gun = _guns[gunId];
    if (gun == null) return;
    _guns[gunId] = gun.copyWith(
      locked: true,
      status: GunStatus.locked,
    );
    _log('Gun $gunId parameters locked');
  }

  @override
  Future<void> unlockGun(String gunId) async {
    final gun = _guns[gunId];
    if (gun == null) return;
    _guns[gunId] = gun.copyWith(
      locked: false,
      status: gun.tested ? GunStatus.ready : GunStatus.pending,
    );
    _log('Gun $gunId unlocked for editing');
  }

  @override
  Future<String> testFire(String gunId) async {
    await Future<void>.delayed(const Duration(milliseconds: 800));
    final gun = _guns[gunId];
    if (gun == null) throw StateError('Gun not found');
    _guns[gunId] = gun.copyWith(tested: true, status: GunStatus.ready);
    _log('Test fire OK — $gunId relay sequence confirmed');
    return 'Sequence started on $gunId';
  }

  @override
  String getCameraStreamUrl(int camIndex) {
    return 'http://192.168.4.1/stream?cam=$camIndex';
  }

  @override
  Future<DashboardStatus> getDashboardStatus() async {
    await Future<void>.delayed(const Duration(milliseconds: 80));
    final age = _lastFire == null
        ? null
        : DateTime.now().difference(_lastFire!).inSeconds.toDouble();
    final wifi = await wifiStatus();
    return DashboardStatus(
      armed: _armed,
      fps: 8.0 + _rng.nextDouble() * 6,
      detections: _rng.nextInt(3),
      birdsToday: 3,
      lastFireAgeSec: age,
      cooldownOk: age == null || age > 30,
      cameraOk: _vision?.linked ?? false,
      events: List.unmodifiable(_events),
      staConnected: wifi.state == WifiJoinState.connected,
      staSsid: wifi.ssid,
      staIp: wifi.ip,
      staState: wifi.state.name,
      apActive: wifi.apActive,
      sweepDwellSec: _sweepDwellSec,
      motionTrack: _motionTrack,
      targetSmallBirds: _targetSmallBirds,
      smallBirdsSensitivity: _smallBirdsSensitivity,
      sweepState: _sweepDwellSec == 0 ? 'off' : _sweepState,
      detectionHeld: false,
      socTempC: 54,
      thermalState: 'ok',
    );
  }

  @override
  Future<void> setCameraSweep({
    required int dwellSec,
    required bool motionTrack,
    bool targetSmallBirds = false,
    String smallBirdsSensitivity = 'medium',
  }) async {
    _sweepDwellSec = dwellSec;
    _motionTrack = motionTrack;
    _targetSmallBirds = targetSmallBirds;
    _smallBirdsSensitivity = smallBirdsSensitivity;
    _sweepState = dwellSec == 0 ? 'off' : 'watching';
    _log(dwellSec == 0
        ? 'Camera sweep off'
        : 'Camera watches ${dwellSec}s then steps');
  }

  @override
  Future<void> nudgeCamera({required double pan, required double tilt}) async {
    _sweepState = 'manual';
    _log('Camera nudge pan=$pan tilt=$tilt');
  }

  @override
  Future<void> setArmed(bool armed) async {
    _armed = armed;
    _log(armed ? 'System ARMED' : 'System DISARMED');
  }

  @override
  Future<void> manualFire({String? gunId}) async {
    await Future<void>.delayed(const Duration(milliseconds: 500));
    _lastFire = DateTime.now();
    _log('Manual fire${gunId != null ? ' → $gunId' : ''}');
  }

  @override
  Future<void> emergencyStop() async {
    _armed = false;
    _timerHold = _timerMin >= 2;
    _log('EMERGENCY STOP — all sequences halted');
  }

  @override
  Future<TimedFire> timedFire() async {
    return TimedFire(
      intervalMin: _timerMin,
      hold: _timerHold,
      enabled: _timerMin >= 2 && !_timerHold,
      secondsUntil: _timerMin >= 2 && !_timerHold ? _timerMin * 60 : null,
    );
  }

  @override
  Future<TimedFire> setTimedFire({
    int? intervalMin,
    String? gunId,
    bool? hold,
  }) async {
    if (intervalMin != null) {
      _timerMin = intervalMin;
      if (intervalMin == 0) _timerHold = false;
    }
    if (hold != null && _timerMin >= 2) _timerHold = hold;
    return timedFire();
  }

  @override
  String get connectionLabel => 'mock';

  @override
  Future<CubiePing> pingCubie({Duration? timeout}) async {
    return CubiePing(ok: true, visionId: _vision?.id ?? 'VN-MOCK0001', model: 'ThunderXe1');
  }

  @override
  Future<List<WifiNetwork>> scanWifi({bool rescan = true}) async {
    await Future<void>.delayed(const Duration(milliseconds: 500));
    return const [
      WifiNetwork(ssid: 'FarmWiFi', signal: 82, rssi: -43, secure: true),
      WifiNetwork(ssid: 'PondRouter', signal: 61, rssi: -57, secure: true),
      WifiNetwork(ssid: 'OpenPond', signal: 38, rssi: -73, secure: false),
    ];
  }

  @override
  Future<WifiJoinAccepted> connectWifi(String ssid, String password) async {
    await Future<void>.delayed(const Duration(milliseconds: 300));
    if (ssid.trim().isEmpty) throw StateError('ssid must be 1–32 characters');
    if (password.isNotEmpty && password.length < 8) {
      throw StateError('password must be empty (open network) or 8–64 characters');
    }
    _wifiSsid = ssid.trim();
    _wifiJoinStarted = DateTime.now();
    _log('Farm Wi-Fi join started ${_wifiSsid!}');
    return WifiJoinAccepted(ssid: _wifiSsid!);
  }

  @override
  Future<WifiStatus> wifiStatus() async {
    await Future<void>.delayed(const Duration(milliseconds: 120));
    if (_wifiSsid == null || _wifiJoinStarted == null) {
      return const WifiStatus();
    }
    final elapsed = DateTime.now().difference(_wifiJoinStarted!);
    if (elapsed < const Duration(seconds: 6)) {
      return WifiStatus(state: WifiJoinState.connecting, ssid: _wifiSsid);
    }
    return WifiStatus(
      state: WifiJoinState.connected,
      ssid: _wifiSsid,
      ip: '192.168.1.42',
      hostname: '${_vision?.id ?? 'VN-MOCK'}.local',
      apActive: false,
      apConcurrent: false,
    );
  }

  @override
  Future<bool> forgetWifi() async {
    await Future<void>.delayed(const Duration(milliseconds: 200));
    _wifiSsid = null;
    _wifiJoinStarted = null;
    _log('Farm Wi-Fi forgotten');
    return true;
  }

  @override
  Future<BirdCensus> getBirdCensus() async {
    await Future<void>.delayed(const Duration(milliseconds: 150));
    return const BirdCensus(
      birdsToday: 3,
      birds90d: 41,
      firesToday: 1,
      savedFrames: 3,
      reattachedToday: 0,
      countDay: '2026-09-12',
      history: [
        DayCount(day: '2026-09-12', birds: 3, fires: 1, snapshots: 3),
        DayCount(day: '2026-09-11', birds: 12, fires: 2, snapshots: 12),
      ],
    );
  }

  @override
  Future<List<BirdCapture>> listCaptures({String? day, int limit = 60}) async {
    await Future<void>.delayed(const Duration(milliseconds: 20));
    final now = DateTime.now();
    return [
      BirdCapture(
        file: '',
        trackId: '1',
        ts: now.subtract(const Duration(hours: 4)).toIso8601String(),
        day: day ?? '2026-09-12',
      ),
      BirdCapture(
        file: '',
        trackId: '2',
        ts: now.subtract(const Duration(hours: 1)).toIso8601String(),
        day: day ?? '2026-09-12',
      ),
      BirdCapture(
        file: '',
        trackId: '3',
        ts: now.toIso8601String(),
        day: day ?? '2026-09-12',
      ),
    ];
  }

  @override
  Future<Uint8List> fetchCaptureBytes(String filename) {
    throw StateError('No photos in demo mode');
  }
}
