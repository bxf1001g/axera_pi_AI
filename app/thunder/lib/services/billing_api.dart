import 'dart:convert';

import 'package:http/http.dart' as http;

/// Talks to `cloud/billing` on the LAN (or a public host later).
class BillingApi {
  BillingApi({
    required this.baseUrl,
    this.idToken = '',
    this.pairingCode = '',
  });

  final String baseUrl;
  final String idToken;
  final String pairingCode;

  Map<String, String> _authHeaders() {
    return {
      'Accept': 'application/json',
      if (idToken.isNotEmpty) 'Authorization': 'Bearer $idToken',
      if (pairingCode.isNotEmpty) 'X-Axonyx-Pairing': pairingCode,
    };
  }

  Uri _u(String path, [Map<String, String>? query]) {
    final root = baseUrl.replaceAll(RegExp(r'/$'), '');
    return Uri.parse('$root$path').replace(queryParameters: query);
  }

  Future<Map<String, dynamic>> _get(
    String path, [
    Map<String, String>? query,
  ]) async {
    final res = await http
        .get(_u(path, query), headers: _authHeaders())
        .timeout(const Duration(seconds: 12));
    return _decode(res);
  }

  Future<Map<String, dynamic>> _post(
    String path,
    Map<String, dynamic> body,
  ) async {
    final res = await http
        .post(
          _u(path),
          headers: {
            'Content-Type': 'application/json',
            ..._authHeaders(),
          },
          body: jsonEncode(body),
        )
        .timeout(const Duration(seconds: 20));
    return _decode(res);
  }

  Map<String, dynamic> _decode(http.Response res) {
    Map<String, dynamic> body;
    try {
      final decoded = jsonDecode(res.body);
      body = decoded is Map<String, dynamic>
          ? decoded
          : <String, dynamic>{'result': decoded};
    } catch (_) {
      body = {'raw': res.body};
    }
    if (res.statusCode < 200 || res.statusCode >= 300) {
      final msg = body['message'] ?? body['error'] ?? 'HTTP ${res.statusCode}';
      throw BillingException(msg.toString());
    }
    return body;
  }

  Future<Map<String, dynamic>?> fetchLease(String deviceUid) async {
    final res = await _get('/billing/lease/$deviceUid');
    final lease = res['lease'];
    if (lease is Map<String, dynamic>) return lease;
    if (lease is Map) return Map<String, dynamic>.from(lease);
    return null;
  }

  Future<Map<String, dynamic>> quote({
    required String customerUid,
    int months = 1,
    String? deviceUid,
  }) {
    return _get('/billing/quote', {
      'customer_uid': customerUid,
      'months': '$months',
      if (deviceUid != null && deviceUid.isNotEmpty) 'device_uid': deviceUid,
    });
  }

  Future<Map<String, dynamic>> createOrder({
    required String deviceUid,
    required String visionId,
    required String customerUid,
    int months = 1,
  }) {
    return _post('/billing/create-order', {
      'device_uid': deviceUid,
      'vision_id': visionId,
      'customer_uid': customerUid,
      'months': months,
    });
  }

  Future<Map<String, dynamic>> confirm({
    required String orderId,
    required String paymentId,
    required String signature,
  }) {
    return _post('/billing/confirm', {
      'order_id': orderId,
      'payment_id': paymentId,
      'signature': signature,
    });
  }

  /// When Checkout shows an error after money was captured, sync by order id.
  Future<Map<String, dynamic>> syncOrder({required String orderId}) {
    return _post('/billing/sync-order', {'order_id': orderId});
  }

  /// Re-push cloud lease state over MQTT when the Cubie missed an earlier update.
  Future<Map<String, dynamic>> pushLease({required String deviceUid}) {
    return _post('/billing/push-lease', {'device_uid': deviceUid});
  }

  /// Fetch structured GST Tax Invoice JSON using the signed customer invoice URL.
  Future<Map<String, dynamic>> fetchInvoice(String signedInvoiceUrl) async {
    final parsed = Uri.parse(signedInvoiceUrl);
    final q = Map<String, String>.from(parsed.queryParameters)
      ..['format'] = 'json';
    final uri = parsed.replace(queryParameters: q);
    final res = await http.get(uri).timeout(const Duration(seconds: 15));
    final decoded = jsonDecode(res.body);
    if (res.statusCode < 200 || res.statusCode >= 300 || decoded is! Map) {
      throw BillingException('Could not load invoice (HTTP ${res.statusCode})');
    }
    final inv = decoded['invoice'];
    if (inv is Map<String, dynamic>) return inv;
    if (inv is Map) return Map<String, dynamic>.from(inv);
    throw BillingException('Malformed invoice payload');
  }
}

class BillingException implements Exception {
  BillingException(this.message);
  final String message;
  @override
  String toString() => message;
}
