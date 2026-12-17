import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import 'secure_creds.dart';

/// SharedPreferences keys used to restore a Cubie session after thunder restarts.
class SessionStore {
  static const setupComplete = 'setup_complete';
  static const operatorName = 'operator_name';
  static const visionNode = 'vision_node';
  static const guns = 'guns';
  static const pairingSecret = 'pairing_secret';
  static const sessionToken = 'conn_session_token';
  /// v1 was the single fog sentence. v2 is the farmer terms page.
  static const termsAccepted = 'terms_accepted_v2';

  static Future<String> readPairingSecret() async {
    final prefs = await SharedPreferences.getInstance();
    var secret = await SecureCreds.read(SecureCreds.pairingSecret);
    final legacy = prefs.getString(pairingSecret) ?? '';
    if (secret.isEmpty && legacy.isNotEmpty) {
      secret = legacy;
      try {
        await SecureCreds.write(SecureCreds.pairingSecret, secret);
        await prefs.remove(pairingSecret);
      } catch (_) {
        // Keep the old copy until the keystore accepts a write.
      }
    } else if (legacy.isNotEmpty) {
      await prefs.remove(pairingSecret);
    }
    return secret;
  }

  static Future<void> writePairingSecret(String secret) async {
    final prefs = await SharedPreferences.getInstance();
    await SecureCreds.write(SecureCreds.pairingSecret, secret);
    await prefs.remove(pairingSecret);
  }

  static Future<String> readSessionToken() async {
    final prefs = await SharedPreferences.getInstance();
    var token = await SecureCreds.read(SecureCreds.sessionToken);
    final legacy = prefs.getString(sessionToken) ?? '';
    if (token.isEmpty && legacy.isNotEmpty) {
      token = legacy;
      try {
        await SecureCreds.write(SecureCreds.sessionToken, token);
        await prefs.remove(sessionToken);
      } catch (_) {}
    } else if (legacy.isNotEmpty) {
      await prefs.remove(sessionToken);
    }
    return token;
  }

  static Future<void> writeSessionToken(String? token) async {
    final prefs = await SharedPreferences.getInstance();
    await SecureCreds.write(SecureCreds.sessionToken, token ?? '');
    await prefs.remove(sessionToken);
  }

  static Future<StoredCubieSession> load() async {
    final prefs = await SharedPreferences.getInstance();
    String visionId = '';
    final visionJson = prefs.getString(visionNode);
    if (visionJson != null && visionJson.isNotEmpty) {
      try {
        final m = jsonDecode(visionJson) as Map<String, dynamic>;
        visionId = (m['id'] as String?) ?? '';
      } catch (_) {}
    }
    final token = await readSessionToken();
    return StoredCubieSession(
      sessionToken: token.isEmpty ? null : token,
      visionId: visionId,
      secret: await readPairingSecret(),
      operatorName: prefs.getString(operatorName) ?? 'Operator',
    );
  }
}

class StoredCubieSession {
  const StoredCubieSession({
    this.sessionToken,
    required this.visionId,
    required this.secret,
    required this.operatorName,
  });

  final String? sessionToken;
  final String visionId;
  final String secret;
  final String operatorName;

  bool get canReauth => secret.isNotEmpty && visionId.isNotEmpty;
}
