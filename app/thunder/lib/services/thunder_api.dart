import 'dart:typed_data';

import '../models/actuator_gun.dart';
import '../models/bird_census.dart';
import '../models/gun_params.dart';
import '../models/discovered_gun.dart';
import '../models/pairing_payload.dart';
import '../models/vision_node.dart';
import '../models/wifi_network.dart';
import '../models/wifi_status.dart';

class DashboardStatus {
  const DashboardStatus({
    this.armed = false,
    this.fps = 0,
    this.detections = 0,
    this.birdsToday = 0,
    this.lastFireAgeSec,
    this.cooldownOk = true,
    this.cameraOk = true,
    this.events = const [],
    this.traffic = const [],
    this.cubieReachable = false,
    this.lastError,
    this.cubieVisionId,
    this.staConnected = false,
    this.staSsid,
    this.staIp,
    this.staState,
    this.apActive = true,
    this.sweepDwellSec = 20,
    this.motionTrack = true,
    this.targetSmallBirds = false,
    this.smallBirdsSensitivity = 'medium',
    this.sweepState = 'off',
    this.detectionHeld = false,
    this.sweepError,
    this.socTempC,
    this.thermalState,
    this.leaseStatus,
    this.leaseAllowFire = true,
    this.leaseCommercialMode = 'rental',
  });

  final bool armed;
  final double fps;
  final int detections;
  final int birdsToday;
  final double? lastFireAgeSec;
  final bool cooldownOk;
  final bool cameraOk;
  final List<String> events;
  final List<BirdCapture> traffic;
  final bool cubieReachable;
  final String? lastError;
  final String? cubieVisionId;
  final bool staConnected;
  final String? staSsid;
  final String? staIp;
  final String? staState;
  final bool apActive;

  /// How long the camera watches before a short left/right step. 0 is off.
  final int sweepDwellSec;
  final bool motionTrack;

  /// When true, class 2 unwanted_birds is fired at as well as class 0 bird.
  final bool targetSmallBirds;

  /// `low` / `medium` / `high` — gap between small-bird-only auto-fires.
  final String smallBirdsSensitivity;
  final String sweepState;
  final bool detectionHeld;
  final String? sweepError;

  /// Hottest Cubie SoC sensor. The board powers itself off at 110 °C.
  final double? socTempC;

  /// `ok`, `warm` (detection slowed) or `hot` (detection and firing paused).
  final String? thermalState;

  /// From Cubie `lease` on `/api/status` — `active` | `grace` | `expired` | …
  final String? leaseStatus;
  final bool leaseAllowFire;
  final String leaseCommercialMode;

  bool get leaseExpired =>
      leaseCommercialMode != 'purchase' &&
      leaseCommercialMode != 'owned' &&
      (leaseAllowFire == false ||
          (leaseStatus ?? '') == 'expired' ||
          (leaseStatus ?? '') == 'paused');

  DashboardStatus copyWith({
    bool? armed,
    double? fps,
    int? detections,
    int? birdsToday,
    double? lastFireAgeSec,
    bool? cooldownOk,
    bool? cameraOk,
    List<String>? events,
    List<BirdCapture>? traffic,
    bool? cubieReachable,
    String? lastError,
    String? cubieVisionId,
    bool? staConnected,
    String? staSsid,
    String? staIp,
    String? staState,
    bool? apActive,
    int? sweepDwellSec,
    bool? motionTrack,
    bool? targetSmallBirds,
    String? smallBirdsSensitivity,
    String? sweepState,
    bool? detectionHeld,
    String? sweepError,
    double? socTempC,
    String? thermalState,
    String? leaseStatus,
    bool? leaseAllowFire,
    String? leaseCommercialMode,
    bool clearError = false,
  }) {
    return DashboardStatus(
      armed: armed ?? this.armed,
      fps: fps ?? this.fps,
      detections: detections ?? this.detections,
      birdsToday: birdsToday ?? this.birdsToday,
      lastFireAgeSec: lastFireAgeSec ?? this.lastFireAgeSec,
      cooldownOk: cooldownOk ?? this.cooldownOk,
      cameraOk: cameraOk ?? this.cameraOk,
      events: events ?? this.events,
      traffic: traffic ?? this.traffic,
      cubieReachable: cubieReachable ?? this.cubieReachable,
      lastError: clearError ? null : (lastError ?? this.lastError),
      cubieVisionId: cubieVisionId ?? this.cubieVisionId,
      staConnected: staConnected ?? this.staConnected,
      staSsid: staSsid ?? this.staSsid,
      staIp: staIp ?? this.staIp,
      staState: staState ?? this.staState,
      apActive: apActive ?? this.apActive,
      sweepDwellSec: sweepDwellSec ?? this.sweepDwellSec,
      motionTrack: motionTrack ?? this.motionTrack,
      targetSmallBirds: targetSmallBirds ?? this.targetSmallBirds,
      smallBirdsSensitivity: smallBirdsSensitivity ?? this.smallBirdsSensitivity,
      sweepState: sweepState ?? this.sweepState,
      detectionHeld: detectionHeld ?? this.detectionHeld,
      sweepError: sweepError ?? this.sweepError,
      socTempC: socTempC ?? this.socTempC,
      thermalState: thermalState ?? this.thermalState,
      leaseStatus: leaseStatus ?? this.leaseStatus,
      leaseAllowFire: leaseAllowFire ?? this.leaseAllowFire,
      leaseCommercialMode:
          leaseCommercialMode ?? this.leaseCommercialMode,
    );
  }
}

/// Cubie radio is in AP mode and refused to scan — the UI must offer manual
/// SSID entry instead of blocking setup (contract: HTTP 503 + manual_entry).
class WifiManualEntryNeeded implements Exception {
  WifiManualEntryNeeded(this.message);
  final String message;
  @override
  String toString() => message;
}

class TimedFire {
  const TimedFire({
    required this.intervalMin,
    this.gunId = '',
    this.hold = false,
    this.enabled = false,
    this.secondsUntil,
    this.lastError = '',
  });

  final int intervalMin;
  final String gunId;
  final bool hold;
  final bool enabled;
  final int? secondsUntil;
  final String lastError;

  factory TimedFire.fromJson(Map<String, dynamic> json) {
    return TimedFire(
      intervalMin: (json['interval_min'] as num?)?.toInt() ?? 0,
      gunId: (json['gun_id'] ?? '').toString(),
      hold: json['hold'] == true,
      enabled: json['enabled'] == true,
      secondsUntil: (json['seconds_until'] as num?)?.toInt(),
      lastError: (json['last_error'] ?? '').toString(),
    );
  }
}

class CubiePing {
  const CubiePing({required this.ok, this.visionId, this.model, this.error});
  final bool ok;
  final String? visionId;
  final String? model;
  final String? error;
}

abstract class ThunderApi {
  Future<bool> validatePairing(PairingPayload payload, String secret);
  Future<VisionNode> completePairing(PairingPayload payload, String operatorName);
  Future<VisionNode> linkVisionNode(PairingPayload payload);
  Future<List<DiscoveredGun>> discoverGuns();
  Future<List<ActuatorGun>> listGuns();
  Future<ActuatorGun> addGun(PairingPayload payload);
  Future<ActuatorGun> pairGunById(String gunId, {int? slot, bool manual = false});
  Future<void> removeGun(String gunId);
  Future<GunParams> getGunParams(String gunId);
  Future<void> setGunParams(String gunId, GunParams params);
  Future<void> lockGun(String gunId);
  Future<void> unlockGun(String gunId);
  Future<String> testFire(String gunId);
  String getCameraStreamUrl(int camIndex);
  Future<DashboardStatus> getDashboardStatus();
  Future<void> setArmed(bool armed);
  Future<void> setCameraSweep({
    required int dwellSec,
    required bool motionTrack,
    bool targetSmallBirds = false,
    String smallBirdsSensitivity = 'medium',
  });
  Future<void> nudgeCamera({required double pan, required double tilt});
  Future<void> manualFire({String? gunId});
  Future<void> emergencyStop();
  Future<TimedFire> timedFire();
  Future<TimedFire> setTimedFire({int? intervalMin, String? gunId, bool? hold});
  Future<CubiePing> pingCubie({Duration? timeout});
  String get connectionLabel;
  Future<List<WifiNetwork>> scanWifi({bool rescan = true});
  Future<WifiJoinAccepted> connectWifi(String ssid, String password);
  Future<WifiStatus> wifiStatus();
  Future<bool> forgetWifi();
  Future<BirdCensus> getBirdCensus();
  Future<List<BirdCapture>> listCaptures({String? day, int limit = 60});
  Future<Uint8List> fetchCaptureBytes(String filename);
}

/// Used until saved connection prefs are read. It does not touch the network,
/// so a paired 4G unit is not probed on Thunder Wi-Fi during startup.
class PendingThunderApi implements ThunderApi {
  Never _later() => throw StateError('connection not loaded');

  @override
  String get connectionLabel => 'starting';

  @override
  Future<CubiePing> pingCubie({Duration? timeout}) async =>
      const CubiePing(ok: false);

  @override
  String getCameraStreamUrl(int camIndex) => '';

  @override
  Future<bool> validatePairing(PairingPayload payload, String secret) => _later();

  @override
  Future<VisionNode> completePairing(PairingPayload payload, String operatorName) =>
      _later();

  @override
  Future<VisionNode> linkVisionNode(PairingPayload payload) => _later();

  @override
  Future<List<DiscoveredGun>> discoverGuns() => _later();

  @override
  Future<List<ActuatorGun>> listGuns() => _later();

  @override
  Future<ActuatorGun> addGun(PairingPayload payload) => _later();

  @override
  Future<ActuatorGun> pairGunById(String gunId, {int? slot, bool manual = false}) =>
      _later();

  @override
  Future<void> removeGun(String gunId) => _later();

  @override
  Future<GunParams> getGunParams(String gunId) => _later();

  @override
  Future<void> setGunParams(String gunId, GunParams params) => _later();

  @override
  Future<void> lockGun(String gunId) => _later();

  @override
  Future<void> unlockGun(String gunId) => _later();

  @override
  Future<String> testFire(String gunId) => _later();

  @override
  Future<DashboardStatus> getDashboardStatus() => _later();

  @override
  Future<void> setArmed(bool armed) => _later();

  @override
  Future<void> setCameraSweep({
    required int dwellSec,
    required bool motionTrack,
    bool targetSmallBirds = false,
    String smallBirdsSensitivity = 'medium',
  }) =>
      _later();

  @override
  Future<void> nudgeCamera({required double pan, required double tilt}) => _later();

  @override
  Future<void> manualFire({String? gunId}) => _later();

  @override
  Future<void> emergencyStop() => _later();

  @override
  Future<TimedFire> timedFire() => _later();

  @override
  Future<TimedFire> setTimedFire({int? intervalMin, String? gunId, bool? hold}) =>
      _later();

  @override
  Future<List<WifiNetwork>> scanWifi({bool rescan = true}) => _later();

  @override
  Future<WifiJoinAccepted> connectWifi(String ssid, String password) => _later();

  @override
  Future<WifiStatus> wifiStatus() => _later();

  @override
  Future<bool> forgetWifi() => _later();

  @override
  Future<BirdCensus> getBirdCensus() => _later();

  @override
  Future<List<BirdCapture>> listCaptures({String? day, int limit = 60}) => _later();

  @override
  Future<Uint8List> fetchCaptureBytes(String filename) => _later();
}
