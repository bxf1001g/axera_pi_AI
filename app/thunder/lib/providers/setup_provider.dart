import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../models/actuator_gun.dart';
import '../models/gun_params.dart';
import '../models/pairing_payload.dart';
import '../models/vision_node.dart';
import '../providers/connection_provider.dart';
import '../services/account_catalog.dart';
import '../services/api_errors.dart';
import '../services/device_claim.dart';
import '../services/fleet_directory.dart';
import '../services/thunder_api.dart';
import '../storage/device_roster.dart';
import '../storage/secure_creds.dart';
import '../storage/session_store.dart';

enum AutoPairResult { paired, needsCode, notFound }

/// Where the signed-in account's box list stands. Idle means not looked up.
enum AccountLookup { idle, loading, ready, empty, error }

class SetupState {
  const SetupState({
    this.ready = false,
    this.setupComplete = false,
    this.reconfiguringGuns = false,
    this.operatorName = '',
    this.visionNode,
    this.guns = const [],
    this.currentGunIndex = 0,
    this.pairingPayload,
    this.secret = '',
    this.loading = false,
    this.addingDevice = false,
    this.roster = const [],
    this.termsAccepted = false,
    this.accountLookup = AccountLookup.idle,
    this.accountDevices = const [],
    this.accountUid = '',
    this.selectedAccountDeviceId,
    this.accountError,
    this.error,
  });

  final bool ready;
  final bool setupComplete;
  final bool reconfiguringGuns;
  final String operatorName;
  final VisionNode? visionNode;
  final List<ActuatorGun> guns;
  final int currentGunIndex;
  final PairingPayload? pairingPayload;
  final String secret;
  final bool loading;
  final bool addingDevice;
  final List<PairedDevice> roster;
  final bool termsAccepted;
  final AccountLookup accountLookup;
  final List<OwnedDevice> accountDevices;
  final String accountUid;
  final String? selectedAccountDeviceId;
  final String? accountError;
  final String? error;

  ActuatorGun? get currentGun {
    if (guns.isEmpty) return null;
    final i = currentGunIndex.clamp(0, guns.length - 1);
    return guns[i];
  }

  int get safeGunIndex {
    if (guns.isEmpty) return 0;
    return currentGunIndex.clamp(0, guns.length - 1);
  }

  bool get allGunsLockedAndTested =>
      guns.isNotEmpty && guns.every((g) => g.locked && g.tested);

  SetupState copyWith({
    bool? ready,
    bool? setupComplete,
    bool? reconfiguringGuns,
    String? operatorName,
    VisionNode? visionNode,
    List<ActuatorGun>? guns,
    int? currentGunIndex,
    PairingPayload? pairingPayload,
    String? secret,
    bool? loading,
    bool? addingDevice,
    List<PairedDevice>? roster,
    bool? termsAccepted,
    AccountLookup? accountLookup,
    List<OwnedDevice>? accountDevices,
    String? accountUid,
    String? selectedAccountDeviceId,
    String? accountError,
    String? error,
    bool clearError = false,
    bool clearAccountError = false,
    bool clearSelectedAccountDevice = false,
  }) {
    return SetupState(
      ready: ready ?? this.ready,
      setupComplete: setupComplete ?? this.setupComplete,
      reconfiguringGuns: reconfiguringGuns ?? this.reconfiguringGuns,
      operatorName: operatorName ?? this.operatorName,
      visionNode: visionNode ?? this.visionNode,
      guns: guns ?? this.guns,
      currentGunIndex: currentGunIndex ?? this.currentGunIndex,
      pairingPayload: pairingPayload ?? this.pairingPayload,
      secret: secret ?? this.secret,
      loading: loading ?? this.loading,
      addingDevice: addingDevice ?? this.addingDevice,
      roster: roster ?? this.roster,
      termsAccepted: termsAccepted ?? this.termsAccepted,
      accountLookup: accountLookup ?? this.accountLookup,
      accountDevices: accountDevices ?? this.accountDevices,
      accountUid: accountUid ?? this.accountUid,
      selectedAccountDeviceId: clearSelectedAccountDevice
          ? null
          : (selectedAccountDeviceId ?? this.selectedAccountDeviceId),
      accountError: clearAccountError ? null : (accountError ?? this.accountError),
      error: clearError ? null : (error ?? this.error),
    );
  }
}

class SetupNotifier extends StateNotifier<SetupState> {
  SetupNotifier(this._ref) : super(const SetupState()) {
    _load();
  }

  final Ref _ref;
  var _accountLoadGen = 0;

  AccountCatalog get _catalog => _ref.read(accountCatalogProvider);

  /// Always the live API for the current connection (do not cache across switches).
  ThunderApi get _api => _ref.read(thunderApiProvider);

  static const _keyComplete = SessionStore.setupComplete;
  static const _keyOperator = SessionStore.operatorName;
  static const _keyVision = SessionStore.visionNode;
  static const _keyGuns = SessionStore.guns;
  static const _keySecret = SessionStore.pairingSecret;

  /// Boxes saved for the signed-in account. Device codes are not read or stored.
  Future<void> loadAccountOverview() async {
    final gen = ++_accountLoadGen;
    final uid = _catalog.signedInUid;
    if (uid == null || uid.isEmpty) {
      if (!mounted || gen != _accountLoadGen) return;
      state = state.copyWith(
        accountLookup: AccountLookup.idle,
        accountDevices: const [],
        accountUid: '',
        clearAccountError: true,
        clearSelectedAccountDevice: true,
      );
      return;
    }
    final switched = state.accountUid.isNotEmpty && state.accountUid != uid;
    state = state.copyWith(
      accountLookup: AccountLookup.loading,
      accountUid: uid,
      accountDevices: switched ? const [] : state.accountDevices,
      clearAccountError: true,
      clearSelectedAccountDevice: switched,
    );
    try {
      final devices = await _catalog.loadOwned(uid);
      if (!mounted || gen != _accountLoadGen) return;
      if (_catalog.signedInUid != uid) return;
      final selected = devices.isEmpty
          ? null
          : (devices.any((d) => d.deviceId == state.selectedAccountDeviceId)
              ? state.selectedAccountDeviceId
              : devices.first.deviceId);
      state = state.copyWith(
        accountLookup:
            devices.isEmpty ? AccountLookup.empty : AccountLookup.ready,
        accountDevices: devices,
        accountUid: uid,
        selectedAccountDeviceId: selected,
        clearSelectedAccountDevice: selected == null,
        clearAccountError: true,
      );
    } catch (_) {
      if (!mounted || gen != _accountLoadGen) return;
      state = state.copyWith(
        accountLookup: AccountLookup.error,
        accountError: 'Could not load the boxes on this account.',
      );
    }
  }

  /// Highlights one owned box. Does not connect or unlock controls.
  void selectAccountDevice(String deviceId) {
    if (!state.accountDevices.any((d) => d.deviceId == deviceId)) return;
    state = state.copyWith(selectedAccountDeviceId: deviceId);
  }

  void clearAccountOverview() {
    _accountLoadGen++;
    state = state.copyWith(
      accountLookup: AccountLookup.idle,
      accountDevices: const [],
      accountUid: '',
      clearAccountError: true,
      clearSelectedAccountDevice: true,
    );
  }

  /// Pull devices saved for this Google account and open the newest one.
  ///
  /// A box saved before the pairing code was stored still needs that code once.
  Future<void> restoreFromCloud({
    required Future<void> Function(ClaimedDevice claim) onRemote,
  }) async {
    List<LinkedDevice> cloud;
    try {
      cloud = await FleetDirectory.loadDevices();
    } catch (_) {
      cloud = const [];
    }
    if (!mounted) return;
    if (cloud.isEmpty) {
      await _publishLocalDevices();
      return;
    }
    var roster = state.roster;
    for (final device in cloud) {
      PairedDevice? known;
      for (final saved in roster) {
        if (saved.visionId == device.deviceId) known = saved;
      }
      final secret = (known?.secret ?? '').isNotEmpty
          ? known!.secret
          : device.pairingCode;
      if (known != null &&
          known.secret.isNotEmpty &&
          known.deviceUid.isNotEmpty &&
          known.mqttPassword.isNotEmpty) {
        continue;
      }
      roster = await DeviceRoster.upsert(
        PairedDevice(
          visionId: device.deviceId,
          model: known?.model ?? 'ThunderXe1',
          secret: secret,
          operatorName: device.operatorName.isNotEmpty
              ? device.operatorName
              : (known?.operatorName ?? ''),
          lastUrl: known?.lastUrl ?? '',
          farmSsid: known?.farmSsid,
          remote: known?.remote ?? secret.isNotEmpty,
          variant: known?.variant ?? 'basic',
          deviceUid: known?.deviceUid ?? '',
          mqttHost: known?.mqttHost ?? '',
          mqttPort: known?.mqttPort ?? 8883,
          mqttUsername: known?.mqttUsername ?? '',
          mqttPassword: known?.mqttPassword ?? '',
          signalUrl: known?.signalUrl ?? '',
          signalToken: known?.signalToken ?? '',
        ),
      );
    }
    if (!mounted) return;
    state = state.copyWith(roster: roster);
    if (state.setupComplete && state.visionNode != null) {
      await _publishLocalDevices();
      return;
    }

    LinkedDevice? pick;
    for (final device in cloud) {
      if (device.pairingCode.isNotEmpty) {
        pick = device;
        break;
      }
    }
    if (pick == null) {
      final first = cloud.first;
      state = state.copyWith(
        pairingPayload: PairingPayload(
          version: 1,
          type: 'vision',
          id: first.deviceId,
          model: 'ThunderXe1',
        ),
      );
      await _publishLocalDevices();
      return;
    }
    state = state.copyWith(
      secret: pick.pairingCode,
      operatorName: pick.operatorName.isNotEmpty
          ? pick.operatorName
          : state.operatorName,
    );
    final result = await DeviceClaim.claim(
      visionId: pick.deviceId,
      pairingCode: pick.pairingCode,
    );
    final claim = result.device;
    if (!mounted || claim == null || !claim.hasCloudAccess) {
      state = state.copyWith(
        pairingPayload: PairingPayload(
          version: 1,
          type: 'vision',
          id: pick.deviceId,
          model: 'ThunderXe1',
        ),
      );
      await _publishLocalDevices();
      return;
    }
    await finishRemoteClaim(claim);
    if (!mounted) return;
    await _publishLocalDevices();
    await onRemote(claim);
  }

  Future<void> _publishLocalDevices() async {
    await FleetDirectory.rememberDevices(
      FleetDirectory.linksFor(
        vision: state.visionNode,
        operatorName: state.operatorName,
        roster: state.roster,
      ),
    );
  }

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    final complete = prefs.getBool(_keyComplete) ?? false;
    final operator = prefs.getString(_keyOperator) ?? '';
    VisionNode? vision;
    final visionJson = prefs.getString(_keyVision);
    if (visionJson != null) {
      final m = jsonDecode(visionJson) as Map<String, dynamic>;
      vision = VisionNode(
        id: m['id'] as String,
        model: m['model'] as String,
        cameraCount: m['cameraCount'] as int? ?? 2,
        linked: m['linked'] as bool? ?? true,
      );
    }
    List<ActuatorGun> guns = [];
    final gunsJson = prefs.getString(_keyGuns);
    if (gunsJson != null) {
      final list = jsonDecode(gunsJson) as List<dynamic>;
      guns = list.map((e) => _gunFromMap(e as Map<String, dynamic>)).toList();
    }
    final secret = await SessionStore.readPairingSecret();
    final termsAccepted = prefs.getBool(SessionStore.termsAccepted) ?? false;
    final alreadyPaired = complete || vision != null;
    var roster = await DeviceRoster.load();
    if (roster.isEmpty && vision != null && secret.isNotEmpty) {
      roster = await DeviceRoster.upsert(
        PairedDevice(
          visionId: vision.id,
          model: vision.model,
          secret: secret,
          operatorName: operator,
        ),
      );
    }
    if (!mounted) return;
    state = state.copyWith(
      ready: true,
      setupComplete: alreadyPaired,
      operatorName: operator,
      visionNode: vision,
      guns: guns,
      secret: secret,
      roster: roster,
      termsAccepted: termsAccepted,
    );
    if (alreadyPaired) {
      await syncGunsFromCubie();
    }
  }

  ActuatorGun _gunFromMap(Map<String, dynamic> m) {
    return ActuatorGun(
      id: m['id'] as String,
      label: m['label'] as String?,
      slot: m['slot'] as int?,
      params: GunParams.fromMap(
        Map<String, int>.from(m['params'] as Map),
      ),
      locked: m['locked'] as bool? ?? false,
      tested: m['tested'] as bool? ?? false,
      status: GunStatus.values[m['status'] as int? ?? 0],
    );
  }

  Map<String, dynamic> _gunToMap(ActuatorGun g) => {
        'id': g.id,
        'label': g.label,
        'slot': g.slot,
        'params': g.params.toMap(),
        'locked': g.locked,
        'tested': g.tested,
        'status': g.status.index,
      };

  bool get _remote => _api.connectionLabel == 'Remote 4G';

  Future<void> _persist() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_keyComplete, state.setupComplete);
    await prefs.setString(_keyOperator, state.operatorName);
    await SessionStore.writePairingSecret(state.secret);
    if (state.visionNode != null) {
      await prefs.setString(
        _keyVision,
        jsonEncode({
          'id': state.visionNode!.id,
          'model': state.visionNode!.model,
          'cameraCount': state.visionNode!.cameraCount,
          'linked': state.visionNode!.linked,
        }),
      );
    }
    await prefs.setString(
      _keyGuns,
      jsonEncode(state.guns.map(_gunToMap).toList()),
    );
    final vision = state.visionNode;
    if (vision != null && state.secret.isNotEmpty) {
      final existing = await DeviceRoster.find(vision.id);
      final roster = await DeviceRoster.upsert(
        PairedDevice(
          visionId: vision.id,
          model: vision.model,
          secret: state.secret,
          operatorName: state.operatorName,
          lastUrl: existing?.lastUrl ?? _api.connectionLabel,
          farmSsid: existing?.farmSsid,
          remote: existing?.remote ?? false,
          variant: existing?.variant ?? 'basic',
          deviceUid: existing?.deviceUid ?? '',
          mqttHost: existing?.mqttHost ?? '',
          mqttPort: existing?.mqttPort ?? 8883,
          mqttUsername: existing?.mqttUsername ?? '',
          mqttPassword: existing?.mqttPassword ?? '',
          signalUrl: existing?.signalUrl ?? '',
          signalToken: existing?.signalToken ?? '',
        ),
      );
      if (mounted) state = state.copyWith(roster: roster);
    }
  }

  void setPairingPayload(PairingPayload payload) {
    state = state.copyWith(pairingPayload: payload, clearError: true);
  }

  void setSecret(String secret) {
    state = state.copyWith(secret: secret.trim().toUpperCase(), clearError: true);
    _persist();
  }

  /// After the phone has reached a box: read its id from `/api/device`,
  /// re-pair silently if this phone already knows the code, otherwise fill
  /// the payload so the farmer only types the printed code once (no QR).
  Future<AutoPairResult> autoPairFoundDevice() async {
    final ping = await _api.pingCubie();
    if (!ping.ok || ping.visionId == null || ping.visionId!.isEmpty) {
      return AutoPairResult.notFound;
    }
    final id = ping.visionId!;
    final payload = PairingPayload(
      version: 1,
      type: 'vision',
      id: id,
      model: ping.model ?? 'ThunderXe1',
    );
    if (!mounted) return AutoPairResult.notFound;
    state = state.copyWith(pairingPayload: payload, clearError: true);

    if (state.setupComplete &&
        !state.addingDevice &&
        state.visionNode?.id == id) {
      final resumed = await _reestablishSession();
      return resumed ? AutoPairResult.paired : AutoPairResult.needsCode;
    }

    var secret = state.secret;
    final known = await DeviceRoster.find(id);
    if (known != null && known.secret.isNotEmpty) {
      secret = known.secret;
      if (!mounted) return AutoPairResult.notFound;
      state = state.copyWith(
        secret: secret,
        operatorName: known.operatorName.isNotEmpty
            ? known.operatorName
            : state.operatorName,
      );
    }
    if (secret.isEmpty) return AutoPairResult.needsCode;

    final ok = await validateAndLink();
    if (!ok) return AutoPairResult.needsCode;
    if (state.operatorName.trim().isEmpty) {
      state = state.copyWith(operatorName: 'Operator');
    }
    final linked = await completeVisionPairing();
    return linked ? AutoPairResult.paired : AutoPairResult.needsCode;
  }

  void beginAddAnotherDevice() {
    state = state.copyWith(
      addingDevice: true,
      pairingPayload: null,
      clearError: true,
    );
  }

  void cancelAddAnotherDevice() {
    state = state.copyWith(addingDevice: false);
  }

  /// Refresh 4G claim credentials onto the roster when this phone only has the code
  /// or still holds a pre-v1 un-scoped signal token.
  Future<PairedDevice> ensureRemoteCredentials(PairedDevice device) async {
    if (device.hasCloudAccess && device.signalToken.startsWith('v1.')) {
      return device;
    }
    if (device.secret.isEmpty) return device;
    final claimed = await DeviceClaim.claim(
      visionId: device.visionId,
      pairingCode: device.secret,
    );
    final claim = claimed.device;
    if (claim == null || !claim.hasCloudAccess) return device;
    final updated = device.copyWith(
      remote: true,
      variant: claim.variant.isNotEmpty ? claim.variant : device.variant,
      deviceUid: claim.deviceUid,
      mqttHost: claim.mqttHost,
      mqttPort: claim.mqttPort,
      mqttUsername: claim.mqttUsername,
      mqttPassword: claim.mqttPassword,
      signalUrl: claim.signalUrl,
      signalToken: claim.signalToken,
      lastUrl: 'remote',
    );
    final roster = await DeviceRoster.upsert(updated);
    if (mounted) state = state.copyWith(roster: roster);
    return updated;
  }

  Future<bool> activateDevice(PairedDevice device) async {
    if (!device.canAutoPair) return false;
    state = state.copyWith(
      visionNode: VisionNode(
        id: device.visionId,
        model: device.model,
        linked: true,
      ),
      secret: device.secret,
      operatorName: device.operatorName.isNotEmpty
          ? device.operatorName
          : state.operatorName,
      guns: const [],
      currentGunIndex: 0,
      setupComplete: true,
      addingDevice: false,
      pairingPayload: PairingPayload(
        version: 1,
        type: 'vision',
        id: device.visionId,
        model: device.model,
      ),
      clearError: true,
    );
    await _persist();
    final conn = _ref.read(connectionProvider);
    final onRemote = conn.mode == ConnectionMode.remote;
    if (onRemote || device.hasCloudAccess) {
      try {
        final ping = await _api.pingCubie();
        if (!mounted) return false;
        final seen = (ping.visionId ?? '').trim().toUpperCase();
        final want = device.visionId.trim().toUpperCase();
        if (!ping.ok) {
          state = state.copyWith(
            error:
                'Cannot reach ${device.visionId} over 4G. Is the stick online?',
          );
          return false;
        }
        if (seen.isNotEmpty && seen != want) {
          state = state.copyWith(
            error:
                'Still linked to $seen — switch did not move to $want. '
                'Open the pond box again from My devices.',
          );
          return false;
        }
      } catch (e) {
        if (!mounted) return false;
        state = state.copyWith(
          error: cubieUserMessage(e, remote: true),
        );
        return false;
      }
      await syncGunsFromCubie();
      return true;
    }
    final ok = await _reestablishSession();
    if (!mounted) return ok;
    if (ok) {
      await syncGunsFromCubie();
      return true;
    }
    state = state.copyWith(
      error:
          'Could not sign in to ${device.visionId}. Join that device’s Wi-Fi and try again.',
    );
    return false;
  }

  Future<void> forgetDevice(String visionId) async {
    try {
      await FleetDirectory.forgetDevice(visionId);
    } catch (_) {}
    final roster = await DeviceRoster.remove(visionId);
    if (!mounted) return;
    if (state.visionNode?.id == visionId) {
      if (roster.isNotEmpty) {
        await activateDevice(roster.first);
        return;
      }
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(_keyComplete, false);
      await prefs.remove(_keyVision);
      await prefs.remove(_keyGuns);
      await prefs.remove(_keySecret);
      if (!mounted) return;
      state = SetupState(ready: true, roster: roster);
      return;
    }
    state = state.copyWith(roster: roster);
  }

  PairingPayload? get _visionPayload {
    if (state.pairingPayload != null && state.pairingPayload!.isVision) {
      return state.pairingPayload;
    }
    final vision = state.visionNode;
    if (vision == null) return null;
    return PairingPayload(
      version: 1,
      type: 'vision',
      id: vision.id,
      model: vision.model,
    );
  }

  Future<bool> validateAndLink() async {
    final payload = _visionPayload;
    if (payload == null || !payload.isVision) {
      state = state.copyWith(error: 'Invalid device QR code');
      return false;
    }
    state = state.copyWith(loading: true, clearError: true);
    try {
      final ok = await _api.validatePairing(payload, state.secret);
      if (!mounted) return false;
      if (!ok) {
        state = state.copyWith(
          loading: false,
          error: 'Wrong device code. Check the code on the device label and try again.',
        );
        return false;
      }
      state = state.copyWith(loading: false, pairingPayload: payload);
      return true;
    } catch (e) {
      if (!mounted) return false;
      state = state.copyWith(loading: false, error: cubieUserMessage(e, remote: _remote));
      return false;
    }
  }

  /// Pairing code was accepted by the signal server. No local HTTP call.
  Future<void> finishRemoteClaim(ClaimedDevice claim) async {
    final name = state.operatorName.trim().isEmpty ? 'Operator' : state.operatorName.trim();
    state = state.copyWith(
      loading: false,
      operatorName: name,
      visionNode: VisionNode(
        id: claim.visionId,
        model: claim.model,
        linked: true,
      ),
      setupComplete: true,
      addingDevice: false,
      pairingPayload: PairingPayload(
        version: 1,
        type: 'vision',
        id: claim.visionId,
        model: claim.model,
      ),
      clearError: true,
    );
    await _persist();
    final roster = await DeviceRoster.upsert(
      PairedDevice(
        visionId: claim.visionId,
        model: claim.model,
        secret: state.secret,
        operatorName: name,
        lastUrl: 'remote',
        remote: true,
        variant: claim.variant,
        deviceUid: claim.deviceUid,
        mqttHost: claim.mqttHost,
        mqttPort: claim.mqttPort,
        mqttUsername: claim.mqttUsername,
        mqttPassword: claim.mqttPassword,
        signalUrl: claim.signalUrl,
        signalToken: claim.signalToken,
      ),
    );
    if (!mounted) return;
    state = state.copyWith(roster: roster);
  }

  Future<bool> completeVisionPairing() async {
    final payload = _visionPayload;
    if (payload == null || !payload.isVision) return false;
    state = state.copyWith(loading: true, clearError: true);
    try {
      final vision = await _api.completePairing(payload, state.operatorName);
      if (!mounted) return false;
      state = state.copyWith(
        loading: false,
        visionNode: vision,
        setupComplete: true,
        addingDevice: false,
      );
      await _persist();
      await syncGunsFromCubie();
      return true;
    } catch (e) {
      if (!mounted) return false;
      state = state.copyWith(loading: false, error: cubieUserMessage(e, remote: _remote));
      return false;
    }
  }

  void setOperatorName(String name) {
    state = state.copyWith(operatorName: name.trim());
  }

  Future<void> saveOperatorName() async {
    await _persist();
  }

  Future<bool> addGunFromDiscovery(
    String gunId, {
    int? slot,
    bool manual = false,
  }) async {
    if (state.guns.any((g) => g.id == gunId.toUpperCase())) {
      state = state.copyWith(error: 'Gun $gunId already added');
      return false;
    }
    state = state.copyWith(loading: true, clearError: true);
    try {
      final gun = await _api.pairGunById(gunId, slot: slot, manual: manual);
      if (!mounted) return false;
      state = state.copyWith(
        loading: false,
        guns: [...state.guns, gun],
      );
      await _persist();
      return true;
    } catch (e) {
      if (!mounted) return false;
      state = state.copyWith(loading: false, error: cubieUserMessage(e, remote: _remote));
      return false;
    }
  }

  Future<bool> addGunFromQr(PairingPayload payload) async {
    if (!payload.isGun) {
      state = state.copyWith(error: 'Scan a gun QR code');
      return false;
    }
    if (state.guns.any((g) => g.id == payload.id)) {
      state = state.copyWith(error: 'Gun ${payload.id} already added');
      return false;
    }
    state = state.copyWith(loading: true, clearError: true);
    try {
      final gun = await _api.addGun(payload);
      if (!mounted) return false;
      state = state.copyWith(
        loading: false,
        guns: [...state.guns, gun],
      );
      await _persist();
      return true;
    } catch (e) {
      if (!mounted) return false;
      state = state.copyWith(loading: false, error: cubieUserMessage(e, remote: _remote));
      return false;
    }
  }

  Future<void> removeGun(String id) async {
    await _api.removeGun(id);
    if (!mounted) return;
    state = state.copyWith(
      guns: state.guns.where((g) => g.id != id).toList(),
    );
    await _persist();
  }

  void selectGunIndex(int index) {
    state = state.copyWith(currentGunIndex: index);
  }

  void previewCurrentGunParams(GunParams params) {
    final gun = state.currentGun;
    if (gun == null) return;
    final guns = [...state.guns];
    guns[state.safeGunIndex] = gun.copyWith(params: params);
    state = state.copyWith(guns: guns);
  }

  Future<void> updateCurrentGunParams(GunParams params) async {
    final gun = state.currentGun;
    if (gun == null) return;
    final ping = await _api.pingCubie();
    if (!ping.ok) {
      throw Exception(
        _remote
            ? 'The 4G link is not up yet. Wait a moment, then try again.'
            : 'Phone cannot reach the device at ${_api.connectionLabel}. '
                'Join Thunder Wi-Fi (axonyx) or the same farm Wi-Fi as the device, '
                'turn off mobile data, and try again.',
      );
    }
    if (gun.locked) await unlockCurrentGun();
    await _api.setGunParams(gun.id, params);
    if (!mounted) return;
    final guns = [...state.guns];
    final i = state.safeGunIndex;
    guns[i] = guns[i].copyWith(params: params);
    state = state.copyWith(guns: guns);
    await _persist();
  }

  Future<bool> _reestablishSession() async {
    final vision = state.visionNode;
    final secret = state.secret;
    if (vision == null || secret.isEmpty) return false;
    if (_api.connectionLabel == 'Remote 4G') {
      try {
        final ping = await _api.pingCubie();
        return ping.ok;
      } catch (_) {
        return false;
      }
    }
    final payload = PairingPayload(version: 1, type: 'vision', id: vision.id);
    try {
      final ok = await _api.validatePairing(payload, secret);
      if (!ok) return false;
      await _api.completePairing(
        payload,
        state.operatorName.isEmpty ? 'Operator' : state.operatorName,
      );
      return true;
    } catch (_) {
      return false;
    }
  }

  Future<void> syncGunsFromCubie() async {
    if (_api.connectionLabel == 'starting') return;
    state = state.copyWith(loading: true, clearError: true);
    try {
      var remote = await _api.listGuns();
      if (!mounted) return;
      if (remote.isEmpty && state.guns.isNotEmpty) {
        final ping = await _api.pingCubie();
        if (!ping.ok) {
          state = state.copyWith(loading: false);
          return;
        }
      }
      state = state.copyWith(guns: remote, loading: false);
      if (state.currentGunIndex >= (remote.isEmpty ? 1 : remote.length)) {
        state = state.copyWith(currentGunIndex: 0);
      }
      await _persist();
    } catch (e) {
      if (!mounted) return;
      final msg = e.toString().toLowerCase();
      if (msg.contains('unauthorized') || msg.contains('401')) {
        final ok = await _reestablishSession();
        if (!mounted) return;
        if (ok) {
          try {
            final remote = await _api.listGuns();
            if (!mounted) return;
            state = state.copyWith(
              guns: remote,
              loading: false,
              clearError: true,
            );
            await _persist();
            return;
          } catch (e2) {
            if (!mounted) return;
            _finishGunSyncError(e2);
            return;
          }
        }
      }
      _finishGunSyncError(e);
    }
  }

  /// Background gun refresh must never paint URLs or host-lookup text on
  /// the dashboard. Keep the last saved list when the phone just missed a beat.
  void _finishGunSyncError(Object e) {
    final keep = state.guns.isNotEmpty &&
        (cubieUnreachableError(e) ||
            e.toString().toLowerCase().contains('4g link'));
    if (keep) {
      state = state.copyWith(loading: false, clearError: true);
      return;
    }
    state = state.copyWith(loading: false, error: cubieUserMessage(e, remote: _remote));
  }

  Future<void> lockCurrentGun() async {
    final gun = state.currentGun;
    if (gun == null) return;
    await _api.lockGun(gun.id);
    if (!mounted) return;
    final guns = [...state.guns];
    guns[state.currentGunIndex] = gun.copyWith(
      locked: true,
      status: GunStatus.locked,
    );
    state = state.copyWith(guns: guns);
    await _persist();
  }

  Future<void> unlockCurrentGun() async {
    final gun = state.currentGun;
    if (gun == null || !gun.locked) return;
    await _api.unlockGun(gun.id);
    if (!mounted) return;
    final guns = [...state.guns];
    guns[state.currentGunIndex] = gun.copyWith(
      locked: false,
      status: gun.tested ? GunStatus.ready : GunStatus.pending,
    );
    state = state.copyWith(guns: guns);
    await _persist();
  }

  Future<void> unlockAllGuns() async {
    if (state.guns.isEmpty) return;
    for (final gun in state.guns) {
      if (gun.locked) await _api.unlockGun(gun.id);
    }
    if (!mounted) return;
    state = state.copyWith(
      guns: state.guns
          .map(
            (g) => g.copyWith(
              locked: false,
              status: g.tested ? GunStatus.ready : GunStatus.pending,
            ),
          )
          .toList(),
    );
    await _persist();
  }

  Future<void> beginReconfigureGuns() async {
    state = state.copyWith(reconfiguringGuns: true, loading: true, clearError: true);
    try {
      await syncGunsFromCubie();
      await unlockAllGuns();
    } catch (e) {
      if (!mounted) rethrow;
      state = state.copyWith(loading: false, error: cubieUserMessage(e, remote: _remote));
      rethrow;
    }
    if (!mounted) return;
    state = state.copyWith(loading: false);
  }

  void endReconfigureGuns() {
    state = state.copyWith(reconfiguringGuns: false);
  }

  Future<String?> testFireCurrentGun() async {
    final gun = state.currentGun;
    if (gun == null) return 'No gun selected';
    try {
      final msg = await _api.testFire(gun.id);
      if (!mounted) return msg;
      final guns = [...state.guns];
      guns[state.currentGunIndex] = gun.copyWith(
        tested: true,
        status: GunStatus.ready,
      );
      state = state.copyWith(guns: guns);
      await _persist();
      return msg;
    } catch (e) {
      return e.toString();
    }
  }

  Future<void> acceptTerms() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(SessionStore.termsAccepted, true);
    if (!mounted) return;
    state = state.copyWith(termsAccepted: true);
  }

  Future<void> completeSetup() async {
    state = state.copyWith(setupComplete: true);
    await _persist();
  }

  Future<void> resetSetup() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.clear();
    if (!mounted) return;
    state = const SetupState();
  }

  /// Drops this phone's copy after the Google account has stored the box.
  Future<void> clearLocalSession() async {
    final prefs = await SharedPreferences.getInstance();
    final roster = await DeviceRoster.load();
    for (final device in roster) {
      await SecureCreds.clearRosterSecrets(device.visionId);
    }
    await SessionStore.writePairingSecret('');
    await SessionStore.writeSessionToken(null);
    await prefs.remove(_keyComplete);
    await prefs.remove(_keyOperator);
    await prefs.remove(_keyVision);
    await prefs.remove(_keyGuns);
    await prefs.remove(_keySecret);
    await prefs.remove(SessionStore.termsAccepted);
    await prefs.remove(DeviceRoster.key);
    if (!mounted) return;
    state = const SetupState(ready: true);
  }
}

/// Where a signed-in phone should land.
String homeForSetup(SetupState setup) {
  if (!setup.ready) return '/';
  if (setup.setupComplete) return '/dashboard';
  switch (setup.accountLookup) {
    case AccountLookup.loading:
    case AccountLookup.error:
    case AccountLookup.empty:
      return '/account';
    case AccountLookup.ready:
      if (setup.accountDevices.isNotEmpty) return '/account';
      return '/wifi';
    case AccountLookup.idle:
      break;
  }
  final savedId = setup.pairingPayload?.id ?? '';
  if (savedId.isNotEmpty) return '/secret';
  return '/wifi';
}

final accountCatalogProvider = Provider<AccountCatalog>(
  (ref) => FirestoreAccountCatalog(),
);

final setupProvider =
    StateNotifierProvider<SetupNotifier, SetupState>((ref) {
  // Do not watch thunderApiProvider here — recreating SetupNotifier on every
  // device switch races _load() against activateDevice and leaves the wrong VN.
  return SetupNotifier(ref);
});
