import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// On-device vault for MQTT password + signal token (Android Keystore /
/// iOS Keychain). Not Firebase — nothing to enable in the console.
class SecureCredsException implements Exception {
  SecureCredsException(this.message);
  final String message;
  @override
  String toString() => message;
}

class SecureCreds {
  SecureCreds._();

  static const _ios = IOSOptions(
    accessibility: KeychainAccessibility.first_unlock_this_device,
  );

  static final FlutterSecureStorage _plugin = const FlutterSecureStorage(
    iOptions: _ios,
  );

  /// In-memory fallback for unit tests (no platform channel).
  static final Map<String, String> _memory = {};
  static bool _useMemory = false;

  @visibleForTesting
  static void useMemoryForTests() {
    _useMemory = true;
    _memory.clear();
  }

  @visibleForTesting
  static void resetForTests() {
    _useMemory = false;
    _memory.clear();
  }

  static const connMqttPass = 'conn_mqtt_pass';
  static const connSignalToken = 'conn_signal_token';
  static const pairingSecret = 'pairing_secret';
  static const sessionToken = 'conn_session_token';

  static String rosterMqttPass(String visionId) =>
      'roster_${_safe(visionId)}_mqtt_pass';

  static String rosterSignalToken(String visionId) =>
      'roster_${_safe(visionId)}_signal_token';

  static String rosterPairingSecret(String visionId) =>
      'roster_${_safe(visionId)}_pairing_secret';

  static String _safe(String visionId) =>
      visionId.trim().replaceAll(RegExp(r'[^A-Za-z0-9_-]'), '_');

  static Future<String> read(String key) async {
    if (_useMemory) return _memory[key] ?? '';
    try {
      return await _plugin.read(key: key) ?? '';
    } catch (_) {
      return '';
    }
  }

  static Future<void> write(String key, String value) async {
    if (value.isEmpty) {
      await delete(key);
      return;
    }
    if (_useMemory) {
      _memory[key] = value;
      return;
    }
    try {
      await _plugin.write(key: key, value: value);
    } catch (_) {
      throw SecureCredsException(
        'Could not save a secret on this phone. Try again.',
      );
    }
  }

  static Future<void> delete(String key) async {
    if (_useMemory) {
      _memory.remove(key);
      return;
    }
    try {
      await _plugin.delete(key: key);
    } catch (_) {
      throw SecureCredsException(
        'Could not remove a saved secret on this phone.',
      );
    }
  }

  static Future<void> writeConnSecrets({
    required String mqttPassword,
    required String signalToken,
  }) async {
    await write(connMqttPass, mqttPassword);
    await write(connSignalToken, signalToken);
  }

  static Future<({String mqttPassword, String signalToken})>
      readConnSecrets() async {
    return (
      mqttPassword: await read(connMqttPass),
      signalToken: await read(connSignalToken),
    );
  }

  static Future<void> clearConnSecrets() async {
    await delete(connMqttPass);
    await delete(connSignalToken);
  }

  static Future<void> writeRosterSecrets({
    required String visionId,
    required String mqttPassword,
    required String signalToken,
    required String pairingSecret,
  }) async {
    final id = visionId.trim();
    if (id.isEmpty) return;
    await write(rosterMqttPass(id), mqttPassword);
    await write(rosterSignalToken(id), signalToken);
    await write(rosterPairingSecret(id), pairingSecret);
  }

  static Future<
      ({String mqttPassword, String signalToken, String pairingSecret})>
      readRosterSecrets(String visionId) async {
    final id = visionId.trim();
    if (id.isEmpty) {
      return (mqttPassword: '', signalToken: '', pairingSecret: '');
    }
    return (
      mqttPassword: await read(rosterMqttPass(id)),
      signalToken: await read(rosterSignalToken(id)),
      pairingSecret: await read(rosterPairingSecret(id)),
    );
  }

  static Future<void> clearRosterSecrets(String visionId) async {
    final id = visionId.trim();
    if (id.isEmpty) return;
    await delete(rosterMqttPass(id));
    await delete(rosterSignalToken(id));
    await delete(rosterPairingSecret(id));
  }
}
