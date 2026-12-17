import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import 'secure_creds.dart';

/// One Thunder box this phone has paired with. Secrets stay on the phone
/// so joining the same Wi-Fi later can re-pair without typing the code.
class PairedDevice {
  const PairedDevice({
    required this.visionId,
    this.model = 'ThunderXe1',
    this.secret = '',
    this.operatorName = '',
    this.lastUrl = '',
    this.farmSsid,
    this.remote = false,
    this.variant = 'basic',
    this.deviceUid = '',
    this.mqttHost = '',
    this.mqttPort = 8883,
    this.mqttUsername = '',
    this.mqttPassword = '',
    this.signalUrl = '',
    this.signalToken = '',
  });

  final String visionId;
  final String model;
  final String secret;
  final String operatorName;
  final String lastUrl;
  final String? farmSsid;
  final bool remote;
  final String variant;
  final String deviceUid;
  final String mqttHost;
  final int mqttPort;
  final String mqttUsername;
  final String mqttPassword;
  final String signalUrl;
  final String signalToken;

  bool get canAutoPair => secret.isNotEmpty && visionId.isNotEmpty;

  /// Ready for MQTT / signal without re-claiming.
  bool get hasCloudAccess =>
      remote &&
      deviceUid.isNotEmpty &&
      mqttPassword.isNotEmpty &&
      signalToken.isNotEmpty;

  /// Metadata only. Pairing code, mqttPassword, and signalToken live in [SecureCreds].
  Map<String, dynamic> toJson() => {
        'visionId': visionId,
        'model': model,
        'operatorName': operatorName,
        'lastUrl': lastUrl,
        'farmSsid': farmSsid,
        'remote': remote,
        'variant': variant,
        'deviceUid': deviceUid,
        'mqttHost': mqttHost,
        'mqttPort': mqttPort,
        'mqttUsername': mqttUsername,
        'signalUrl': signalUrl,
      };

  factory PairedDevice.fromJson(Map<String, dynamic> json) {
    return PairedDevice(
      visionId: json['visionId'] as String? ?? '',
      model: json['model'] as String? ?? 'ThunderXe1',
      secret: json['secret'] as String? ?? '',
      operatorName: json['operatorName'] as String? ?? '',
      lastUrl: json['lastUrl'] as String? ?? '',
      farmSsid: json['farmSsid'] as String?,
      remote: json['remote'] == true,
      variant: json['variant'] as String? ?? 'basic',
      deviceUid: json['deviceUid'] as String? ?? '',
      mqttHost: json['mqttHost'] as String? ?? '',
      mqttPort: json['mqttPort'] is num ? (json['mqttPort'] as num).toInt() : 8883,
      mqttUsername: json['mqttUsername'] as String? ?? '',
      // Legacy plaintext fields — hydrated/migrated in DeviceRoster.load.
      mqttPassword: json['mqttPassword'] as String? ?? '',
      signalUrl: json['signalUrl'] as String? ?? '',
      signalToken: json['signalToken'] as String? ?? '',
    );
  }

  PairedDevice copyWith({
    String? model,
    String? secret,
    String? operatorName,
    String? lastUrl,
    String? farmSsid,
    bool? remote,
    String? variant,
    String? deviceUid,
    String? mqttHost,
    int? mqttPort,
    String? mqttUsername,
    String? mqttPassword,
    String? signalUrl,
    String? signalToken,
  }) {
    return PairedDevice(
      visionId: visionId,
      model: model ?? this.model,
      secret: secret ?? this.secret,
      operatorName: operatorName ?? this.operatorName,
      lastUrl: lastUrl ?? this.lastUrl,
      farmSsid: farmSsid ?? this.farmSsid,
      remote: remote ?? this.remote,
      variant: variant ?? this.variant,
      deviceUid: deviceUid ?? this.deviceUid,
      mqttHost: mqttHost ?? this.mqttHost,
      mqttPort: mqttPort ?? this.mqttPort,
      mqttUsername: mqttUsername ?? this.mqttUsername,
      mqttPassword: mqttPassword ?? this.mqttPassword,
      signalUrl: signalUrl ?? this.signalUrl,
      signalToken: signalToken ?? this.signalToken,
    );
  }
}

class DeviceRoster {
  static const key = 'paired_devices';

  static Future<List<PairedDevice>> load() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(key);
    if (raw == null || raw.isEmpty) return [];
    try {
      final list = jsonDecode(raw) as List<dynamic>;
      final decoded = list
          .whereType<Map>()
          .map((m) => PairedDevice.fromJson(Map<String, dynamic>.from(m)))
          .where((d) => d.visionId.isNotEmpty)
          .toList();
      final hydrated = <PairedDevice>[];
      var rewritePlaintext = false;
      for (final d in decoded) {
        final secured = await SecureCreds.readRosterSecrets(d.visionId);
        var mqtt = secured.mqttPassword;
        var token = secured.signalToken;
        var secret = secured.pairingSecret;
        final hadLegacy = d.mqttPassword.isNotEmpty ||
            d.signalToken.isNotEmpty ||
            d.secret.isNotEmpty;
        if (mqtt.isEmpty && d.mqttPassword.isNotEmpty) {
          mqtt = d.mqttPassword;
        }
        if (token.isEmpty && d.signalToken.isNotEmpty) {
          token = d.signalToken;
        }
        if (secret.isEmpty && d.secret.isNotEmpty) {
          secret = d.secret;
        }
        if (mqtt.isNotEmpty || token.isNotEmpty || secret.isNotEmpty) {
          await SecureCreds.writeRosterSecrets(
            visionId: d.visionId,
            mqttPassword: mqtt,
            signalToken: token,
            pairingSecret: secret,
          );
        }
        if (hadLegacy) rewritePlaintext = true;
        hydrated.add(
          d.copyWith(mqttPassword: mqtt, signalToken: token, secret: secret),
        );
      }
      if (rewritePlaintext) {
        await prefs.setString(
          key,
          jsonEncode(hydrated.map((d) => d.toJson()).toList()),
        );
      }
      return hydrated;
    } catch (_) {
      return [];
    }
  }

  static Future<PairedDevice?> find(String visionId) async {
    final id = visionId.trim();
    if (id.isEmpty) return null;
    final all = await load();
    for (final d in all) {
      if (d.visionId == id) return d;
    }
    return null;
  }

  static Future<List<PairedDevice>> upsert(PairedDevice device) async {
    if (device.visionId.isEmpty) return load();
    final all = await load();
    final next = <PairedDevice>[
      device,
      ...all.where((d) => d.visionId != device.visionId),
    ];
    await SecureCreds.writeRosterSecrets(
      visionId: device.visionId,
      mqttPassword: device.mqttPassword,
      signalToken: device.signalToken,
      pairingSecret: device.secret,
    );
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(
      key,
      jsonEncode(next.map((d) => d.toJson()).toList()),
    );
    return next;
  }

  static Future<List<PairedDevice>> remove(String visionId) async {
    final id = visionId.trim();
    final next = (await load()).where((d) => d.visionId != id).toList();
    await SecureCreds.clearRosterSecrets(id);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(
      key,
      jsonEncode(next.map((d) => d.toJson()).toList()),
    );
    return next;
  }
}
