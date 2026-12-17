import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../services/device_claim.dart';
import '../services/http_thunder_api.dart';
import '../services/mock_thunder_api.dart';
import '../services/remote_thunder_api.dart';
import '../services/thunder_api.dart';
import '../services/cubie_endpoint.dart';
import '../storage/secure_creds.dart';
import '../storage/session_store.dart';

/// How the phone reaches the vision node at a remote pond.
enum ConnectionMode {
  /// Phone joins Cubie AP `axonyx` → http://192.168.4.1
  cubieHotspot,

  /// Phone + Cubie on LTE SIM router Wi‑Fi (no public internet required for local API).
  simRouter,

  /// Cubie and phone on farm LAN / home bench (e.g. 192.168.137.64).
  lan,

  /// Phone USB-debugged to PC; adb reverse + PC proxy to Cubie.
  usbDev,

  /// Phone on the Internet. MQTT for commands, WebRTC for video.
  remote,
}

class ConnectionConfig {
  const ConnectionConfig({
    this.useMock = false,
    this.baseUrl = 'http://192.168.4.1:8080',
    this.sessionToken,
    this.mode = ConnectionMode.cubieHotspot,
    this.farmLanUrl,
    this.farmSsid,
    this.mqttHost = 'n11eb810.ala.asia-southeast1.emqxsl.com',
    this.mqttPort = 8883,
    this.mqttUsername = 'TXE1-000001',
    this.mqttPassword = '',
    this.signalUrl = 'wss://signal.axonyxquantum.com/ws',
    this.signalToken = '',
    this.deviceUid = '',
    this.billingBaseUrl = 'https://billing.axonyxquantum.com',
    this.prefsLoaded = false,
  });

  final bool useMock;
  final String baseUrl;
  final String? sessionToken;
  final ConnectionMode mode;

  /// Farm-LAN URL learned from a verified STA join (e.g. http://192.168.1.42:8080).
  final String? farmLanUrl;
  final String? farmSsid;
  final String mqttHost;
  final int mqttPort;
  final String mqttUsername;
  final String mqttPassword;
  final String signalUrl;
  final String signalToken;
  final String deviceUid;

  /// `cloud/billing` base URL (LAN PC for bench; public host in production).
  final String billingBaseUrl;

  /// False until the saved connection has been read. Until then the app must
  /// not assume Thunder Wi-Fi.
  final bool prefsLoaded;

  bool get onFarmLan =>
      farmLanUrl != null && baseUrl == farmLanUrl && !useMock;

  /// Cubie was told to join [farmSsid] and left the `axonyx` hotspot.
  /// The phone must join that SSID and VERIFY a LAN URL — not 192.168.4.1.
  bool get awaitingFarmPhoneJoin =>
      !useMock &&
      (farmSsid?.isNotEmpty ?? false) &&
      !onFarmLan &&
      (mode == ConnectionMode.cubieHotspot ||
          baseUrl.contains('192.168.4.1'));

  ConnectionConfig copyWith({
    bool? useMock,
    String? baseUrl,
    String? sessionToken,
    ConnectionMode? mode,
    String? farmLanUrl,
    String? farmSsid,
    String? mqttHost,
    int? mqttPort,
    String? mqttUsername,
    String? mqttPassword,
    String? signalUrl,
    String? signalToken,
    String? deviceUid,
    String? billingBaseUrl,
    bool? prefsLoaded,
    bool clearToken = false,
    bool clearFarmLan = false,
    bool clearFarmLanUrl = false,
    bool clearFarmSsid = false,
  }) {
    return ConnectionConfig(
      useMock: useMock ?? this.useMock,
      baseUrl: baseUrl ?? this.baseUrl,
      sessionToken: clearToken ? null : (sessionToken ?? this.sessionToken),
      mode: mode ?? this.mode,
      farmLanUrl: (clearFarmLan || clearFarmLanUrl)
          ? null
          : (farmLanUrl ?? this.farmLanUrl),
      farmSsid: (clearFarmLan || clearFarmSsid)
          ? null
          : (farmSsid ?? this.farmSsid),
      mqttHost: mqttHost ?? this.mqttHost,
      mqttPort: mqttPort ?? this.mqttPort,
      mqttUsername: mqttUsername ?? this.mqttUsername,
      mqttPassword: mqttPassword ?? this.mqttPassword,
      signalUrl: signalUrl ?? this.signalUrl,
      signalToken: signalToken ?? this.signalToken,
      deviceUid: deviceUid ?? this.deviceUid,
      billingBaseUrl: billingBaseUrl ?? this.billingBaseUrl,
      prefsLoaded: prefsLoaded ?? this.prefsLoaded,
    );
  }
}

class ConnectionNotifier extends StateNotifier<ConnectionConfig> {
  ConnectionNotifier() : super(const ConnectionConfig()) {
    _load();
  }

  static const _keyMock = 'conn_use_mock';
  static const _keyUrl = 'conn_base_url';
  static const _keyToken = 'conn_session_token';
  static const _keyMode = 'conn_mode';
  static const _keyFarmLan = 'conn_farm_lan_url';
  static const _keyFarmSsid = 'conn_farm_ssid';
  static const _keyMqttHost = 'conn_mqtt_host';
  static const _keyMqttPort = 'conn_mqtt_port';
  static const _keyMqttUser = 'conn_mqtt_user';
  static const _keyMqttPass = 'conn_mqtt_pass';
  static const _keySignalUrl = 'conn_signal_url';
  static const _keySignalToken = 'conn_signal_token';
  static const _keyDeviceUid = 'conn_device_uid';
  static const _keyBillingUrl = 'conn_billing_url';

  /// Bumped on every save so a slow prefs read cannot put the camera address back.
  int _rev = 0;

  bool _cameraSide(String host) {
    return host == '192.168.0.60' ||
        host == '192.168.0.10' ||
        host.startsWith('192.168.137.');
  }

  Future<void> _load() async {
    final rev = _rev;
    final prefs = await SharedPreferences.getInstance();
    if (rev != _rev) return;
    var url = prefs.getString(_keyUrl) ?? 'http://192.168.4.1:8080';
    var farm = prefs.getString(_keyFarmLan);
    final baseHost = Uri.tryParse(url)?.host ?? '';
    final farmHost = Uri.tryParse(farm ?? '')?.host ?? '';
    if (_cameraSide(baseHost)) {
      url = 'http://192.168.4.1:8080';
      await prefs.setString(_keyUrl, url);
    }
    if (_cameraSide(farmHost)) {
      farm = null;
      await prefs.remove(_keyFarmLan);
    }
    if (rev != _rev) return;
    final modeIdx = prefs.getInt(_keyMode) ?? ConnectionMode.cubieHotspot.index;
    // Non-secret prefs first so farm SSID / URL are visible before Keystore I/O.
    final sessionToken = await SessionStore.readSessionToken();
    state = ConnectionConfig(
      useMock: prefs.getBool(_keyMock) ?? false,
      baseUrl: url,
      sessionToken: sessionToken.isEmpty ? null : sessionToken,
      mode: ConnectionMode.values[modeIdx.clamp(0, ConnectionMode.values.length - 1)],
      farmLanUrl: farm,
      farmSsid: prefs.getString(_keyFarmSsid),
      mqttHost: prefs.getString(_keyMqttHost) ??
          const ConnectionConfig().mqttHost,
      mqttPort: prefs.getInt(_keyMqttPort) ?? 8883,
      mqttUsername: prefs.getString(_keyMqttUser) ??
          const ConnectionConfig().mqttUsername,
      signalUrl: prefs.getString(_keySignalUrl) ??
          const ConnectionConfig().signalUrl,
      deviceUid: prefs.getString(_keyDeviceUid) ??
          const ConnectionConfig().deviceUid,
      // Production host only — ignore any old LAN / prefs override.
      billingBaseUrl: const ConnectionConfig().billingBaseUrl,
      prefsLoaded: true,
    );
    final secrets = await _loadConnSecrets(prefs);
    if (rev != _rev) return;
    if (secrets.mqttPassword.isNotEmpty || secrets.signalToken.isNotEmpty) {
      state = state.copyWith(
        mqttPassword: secrets.mqttPassword,
        signalToken: secrets.signalToken,
      );
    }
  }

  /// Prefer Keystore/Keychain; one-shot migrate legacy SharedPreferences blobs.
  Future<({String mqttPassword, String signalToken})> _loadConnSecrets(
    SharedPreferences prefs,
  ) async {
    final secured = await SecureCreds.readConnSecrets();
    var mqtt = secured.mqttPassword;
    var token = secured.signalToken;
    final legacyPass = prefs.getString(_keyMqttPass) ?? '';
    final legacyToken = prefs.getString(_keySignalToken) ?? '';
    var migrated = false;
    if (mqtt.isEmpty && legacyPass.isNotEmpty) {
      mqtt = legacyPass;
      migrated = true;
    }
    if (token.isEmpty && legacyToken.isNotEmpty) {
      token = legacyToken;
      migrated = true;
    }
    if (migrated) {
      await SecureCreds.writeConnSecrets(
        mqttPassword: mqtt,
        signalToken: token,
      );
    }
    if (legacyPass.isNotEmpty || legacyToken.isNotEmpty) {
      await prefs.remove(_keyMqttPass);
      await prefs.remove(_keySignalToken);
    }
    return (mqttPassword: mqtt, signalToken: token);
  }

  Future<void> setBillingBaseUrl(String _) async {
    // Kept for API compatibility; Subscription always uses production.
    final cleaned = const ConnectionConfig().billingBaseUrl;
    _rev++;
    state = state.copyWith(billingBaseUrl: cleaned, prefsLoaded: true);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_keyBillingUrl, cleaned);
  }

  /// Drops the 4G login saved on this phone. The Google account still has the box.
  Future<void> forgetLink() async {
    _rev++;
    const fresh = ConnectionConfig(prefsLoaded: true);
    state = fresh;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_keyMock, false);
    await prefs.setString(_keyUrl, fresh.baseUrl);
    await prefs.remove(_keyToken);
    await SessionStore.writeSessionToken(null);
    await prefs.setInt(_keyMode, ConnectionMode.cubieHotspot.index);
    await prefs.remove(_keyFarmLan);
    await prefs.remove(_keyFarmSsid);
    await prefs.remove(_keyMqttPass);
    await prefs.remove(_keySignalToken);
    await prefs.remove(_keyDeviceUid);
    await SecureCreds.clearConnSecrets();
  }

  Future<void> setRemote({
    required String mqttHost,
    required int mqttPort,
    required String mqttUsername,
    required String mqttPassword,
    required String signalUrl,
    required String signalToken,
    required String deviceUid,
  }) async {
    _rev++;
    state = state.copyWith(
      useMock: false,
      mode: ConnectionMode.remote,
      mqttHost: mqttHost.trim(),
      mqttPort: mqttPort,
      mqttUsername: mqttUsername.trim(),
      mqttPassword: mqttPassword,
      signalUrl: signalUrl.trim(),
      signalToken: signalToken.trim(),
      deviceUid: deviceUid.trim(),
      prefsLoaded: true,
    );
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_keyMock, false);
    await prefs.setInt(_keyMode, ConnectionMode.remote.index);
    await prefs.setString(_keyMqttHost, state.mqttHost);
    await prefs.setInt(_keyMqttPort, state.mqttPort);
    await prefs.setString(_keyMqttUser, state.mqttUsername);
    await prefs.setString(_keySignalUrl, state.signalUrl);
    await prefs.setString(_keyDeviceUid, state.deviceUid);
    await SecureCreds.writeConnSecrets(
      mqttPassword: state.mqttPassword,
      signalToken: state.signalToken,
    );
    // Drop any leftover plaintext from older builds.
    await prefs.remove(_keyMqttPass);
    await prefs.remove(_keySignalToken);
  }

  Future<void> setUseMock(bool useMock) async {
    state = state.copyWith(useMock: useMock);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_keyMock, useMock);
  }

  Future<void> setBaseUrl(String url, {ConnectionMode? mode}) async {
    final normalized = normalizeCubieBaseUrl(url);
    if (!allowsCubieBaseUrl(normalized)) {
      throw StateError('Use the device address on your local network.');
    }
    _rev++;
    state = state.copyWith(baseUrl: normalized, mode: mode);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_keyUrl, normalized);
    if (mode != null) await prefs.setInt(_keyMode, mode.index);
  }

  Future<void> useCubieHotspot() async {
    await setUseMock(false);
    await setBaseUrl('http://192.168.4.1:8080', mode: ConnectionMode.cubieHotspot);
  }

  /// Remember the farm SSID as soon as Cubie accepts CONNECT (before the AP dies).
  /// Drops any previous LAN IP — that address belonged to the old network.
  Future<void> saveFarmSsid(String ssid) async {
    final trimmed = ssid.trim();
    if (trimmed.isEmpty) return;
    state = state.copyWith(farmSsid: trimmed, clearFarmLanUrl: true);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_keyFarmSsid, trimmed);
    await prefs.remove(_keyFarmLan);
  }

  /// Remember a verified farm-LAN URL (from `WifiStatus.lanBaseUrl`).
  Future<void> saveFarmLan({
    required String lanUrl,
    String? ssid,
    bool clearSsid = false,
  }) async {
    final normalized = normalizeCubieBaseUrl(lanUrl);
    state = state.copyWith(
      farmLanUrl: normalized,
      farmSsid: ssid,
      clearFarmSsid: clearSsid && (ssid == null || ssid.isEmpty),
    );
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_keyFarmLan, normalized);
    if (ssid != null && ssid.isNotEmpty) {
      await prefs.setString(_keyFarmSsid, ssid);
    } else if (clearSsid) {
      await prefs.remove(_keyFarmSsid);
    }
  }

  Future<void> dropCameraAddress() async {
    final baseHost = Uri.tryParse(state.baseUrl)?.host ?? '';
    final farmHost = Uri.tryParse(state.farmLanUrl ?? '')?.host ?? '';
    if (_cameraSide(baseHost)) {
      await setBaseUrl(
        'http://192.168.4.1:8080',
        mode: ConnectionMode.cubieHotspot,
      );
    }
    if (_cameraSide(farmHost)) {
      _rev++;
      state = state.copyWith(clearFarmLanUrl: true);
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_keyFarmLan);
    }
  }
  Future<bool> useFarmLan() async {
    final lan = state.farmLanUrl;
    if (lan == null || lan.isEmpty) return false;
    await setUseMock(false);
    await setBaseUrl(lan, mode: ConnectionMode.lan);
    return true;
  }

  Future<void> clearFarmLan() async {
    state = state.copyWith(clearFarmLan: true);
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_keyFarmLan);
    await prefs.remove(_keyFarmSsid);
  }

  Future<void> setSessionToken(String? token) async {
    if (token == null || token.isEmpty) {
      state = state.copyWith(clearToken: true);
      await SessionStore.writeSessionToken(null);
      return;
    }
    state = state.copyWith(sessionToken: token);
    await SessionStore.writeSessionToken(token);
  }
}

/// Accept `10.0.0.5`, `10.0.0.5:8080`, or `http://host:8080`.
String normalizeCubieBaseUrl(String raw) {
  var s = raw.trim();
  if (s.isEmpty) return s;
  if (!s.contains('://')) s = 'http://$s';
  s = s.replaceAll(RegExp(r'/+$'), '');
  final uri = Uri.tryParse(s);
  if (uri == null || uri.host.isEmpty) return s;
  final port = uri.hasPort ? uri.port : 8080;
  return '${uri.scheme}://${uri.host}:$port';
}

final connectionProvider =
    StateNotifierProvider<ConnectionNotifier, ConnectionConfig>((ref) {
  return ConnectionNotifier();
});

final thunderApiProvider = Provider<ThunderApi>((ref) {
  // Rebuild only when the route to the device changes — not when the session
  // token is saved, or in-flight save/fire is torn down mid-request.
  final conn = ref.watch(
    connectionProvider.select(
      (c) => (
        c.prefsLoaded,
        c.useMock,
        c.baseUrl,
        c.mode,
        c.mqttHost,
        c.mqttPort,
        c.mqttUsername,
        c.mqttPassword,
        c.deviceUid,
      ),
    ),
  );
  if (!conn.$1) return PendingThunderApi();
  if (conn.$2) return MockThunderApi();
  if (conn.$4 == ConnectionMode.remote) {
    return RemoteThunderApi(
      host: conn.$5,
      port: conn.$6,
      username: conn.$7,
      password: conn.$8,
      deviceUid: conn.$9,
    );
  }
  return HttpThunderApi(
    baseUrl: conn.$3,
    sessionToken: ref.read(connectionProvider).sessionToken,
    onSessionToken: (token) {
      ref.read(connectionProvider.notifier).setSessionToken(
            token.isEmpty ? null : token,
          );
    },
  );
});

Future<void> applyClaimedRemote(
  ConnectionNotifier notifier,
  ClaimedDevice claim,
) {
  return notifier.setRemote(
    mqttHost: claim.mqttHost,
    mqttPort: claim.mqttPort,
    mqttUsername: claim.mqttUsername,
    mqttPassword: claim.mqttPassword,
    signalUrl: claim.signalUrl,
    signalToken: claim.signalToken,
    deviceUid: claim.deviceUid,
  );
}
