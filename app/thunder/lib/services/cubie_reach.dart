import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../providers/connection_provider.dart';
import '../storage/session_store.dart';
import 'cubie_endpoint.dart';
import 'http_thunder_api.dart';
import 'thunder_api.dart';

/// Best-effort phone-hotspot guess from SSID spelling.
/// Many phone hotspots (e.g. bench `BXF`) use custom names, so this can miss.
/// Treat a hit as "very likely to fail", not proof — and a miss as "unknown".
bool looksLikePhoneHotspot(String? ssid) {
  final s = (ssid ?? '').toLowerCase();
  if (s.isEmpty) return false;
  const needles = [
    'hotspot',
    'iphone',
    'androidap',
    'vivo ',
    'galaxy',
    's24',
    's23',
    'pixel',
    'oneplus',
  ];
  return needles.any(s.contains);
}

/// URLs the phone should try, in farmer-friendly order (no typed IP).
List<String> cubieCandidateUrls({
  required ConnectionConfig conn,
  String visionId = '',
}) {
  final out = <String>[];
  void add(String? raw) {
    if (raw == null || raw.trim().isEmpty) return;
    final url = normalizeCubieBaseUrl(raw);
    if (url.isEmpty || !allowsCubieBaseUrl(url) || out.contains(url)) return;
    out.add(url);
  }

  add(conn.farmLanUrl);
  if (visionId.startsWith('VN-')) {
    final host = visionId.contains('.') ? visionId : '$visionId.local';
    final mdns = 'http://$host:8080';
    if (!out.contains(mdns)) out.add(mdns);
  }
  // Factory hostname. The vision id is not the device's network name.
  add('http://radxa-cubie-a7s.local:8080');
  add(conn.baseUrl);
  add('http://192.168.4.1:8080');
  return out;
}

/// Hosts on a /24, nearest to [near] first, so a neighbour on the same
/// router is checked before the rest of the network.
List<int> lanHostOrder(int near) {
  final hosts = <int>[for (var i = 1; i <= 254; i++) i];
  hosts.sort((a, b) {
    final byDistance = (a - near).abs().compareTo((b - near).abs());
    if (byDistance != 0) return byDistance;
    return a.compareTo(b);
  });
  return hosts;
}

/// DHCP leases on a home router usually sit around .100, so those are
/// checked before a full walk of the subnet.
List<int> _scanHostOrder(int near) {
  final first = <int>[];
  final seen = <int>{};
  void add(int n) {
    if (n < 1 || n > 254 || !seen.add(n)) return;
    first.add(n);
  }

  for (var n = 100; n <= 130; n++) {
    add(n);
  }
  for (final n in lanHostOrder(near)) {
    add(n);
  }
  return first;
}

/// The camera lives at 192.168.0.60, on a cable the phone is not on.
/// 192.168.0.10 and 192.168.137.64 are the Cubie's other jacks, also not Wi-Fi.
bool isCameraSideHost(String host) {
  return host == '192.168.0.60' ||
      host == '192.168.0.10' ||
      host.startsWith('192.168.137.');
}

bool _offPhoneSubnet(String url, List<_LanPrefix> prefixes) {
  final host = Uri.tryParse(normalizeCubieBaseUrl(url))?.host ?? '';
  if (host.isEmpty || isCameraSideHost(host)) return true;
  final parts = host.split('.');
  if (parts.length != 4) return false;
  final prefix = '${parts[0]}.${parts[1]}.${parts[2]}';
  if (prefixes.isEmpty) return false;
  return !prefixes.any((p) => p.prefix == prefix);
}

/// Probe each candidate until Cubie answers. Farmer never types an IP.
/// [scanLan] walks every address on this phone's Wi-Fi and can take about
/// half a minute. Pairing skips that walk; Find device still uses it.
Future<String?> findReachableCubie({
  required ConnectionConfig conn,
  String visionId = '',
  bool scanLan = true,
}) async {
  var id = visionId;
  if (id.isEmpty) {
    id = (await SessionStore.load()).visionId;
  }
  final candidates = <String>[];
  final prefixes = await _phoneLanPrefixes();
  for (final prefix in prefixes) {
    debugPrint('Thunder phone ${prefix.prefix}.${prefix.nearLast}');
  }
  final onHotspotLan = prefixes.any((p) => p.prefix == '192.168.4');
  final saved = conn.farmLanUrl;
  if (saved != null &&
      saved.isNotEmpty &&
      !_offPhoneSubnet(saved, prefixes)) {
    candidates.add(saved);
  }
  final current = conn.baseUrl;
  if (current.isNotEmpty &&
      !_offPhoneSubnet(current, prefixes) &&
      !candidates.contains(normalizeCubieBaseUrl(current))) {
    candidates.add(current);
  }
  if (onHotspotLan) candidates.add('http://192.168.4.1:8080');
  final probes = <Future<String?>>[
    if (scanLan) scanSameNetwork(visionId: id, prefixes: prefixes),
    for (final url in candidates)
      _pingUrl(url, timeout: const Duration(milliseconds: 1200)),
  ];
  if (probes.isEmpty) return null;
  return _firstReachable(probes);
}

Future<String?> _pingUrl(
  String url, {
  Duration timeout = const Duration(milliseconds: 1200),
}) async {
  try {
    final ping = await HttpThunderApi(baseUrl: url).pingCubie(timeout: timeout);
    if (ping.ok) return url;
  } catch (_) {}
  return null;
}

Future<String?> _firstReachable(List<Future<String?>> futures) {
  if (futures.isEmpty) return Future.value(null);
  final done = Completer<String?>();
  var left = futures.length;
  for (final future in futures) {
    future.then((url) {
      if (url != null && !done.isCompleted) done.complete(url);
      left -= 1;
      if (left == 0 && !done.isCompleted) done.complete(null);
    }).catchError((_) {
      left -= 1;
      if (left == 0 && !done.isCompleted) done.complete(null);
    });
  }
  return done.future;
}

class _LanPrefix {
  const _LanPrefix(this.prefix, this.nearLast, {this.skipOwn = true});
  final String prefix;
  final int nearLast;
  final bool skipOwn;
}

bool _privateIpv4(String ip) {
  final parts = ip.split('.');
  if (parts.length != 4) return false;
  final a = int.tryParse(parts[0]);
  final b = int.tryParse(parts[1]);
  if (a == null || b == null) return false;
  if (a == 10) return true;
  if (a == 192 && b == 168) return true;
  if (a == 172 && b >= 16 && b <= 31) return true;
  return false;
}

bool _wifiInterface(String name) {
  final n = name.toLowerCase();
  return n.contains('wlan') ||
      n.contains('wifi') ||
      n.contains('eth') ||
      n.startsWith('en');
}

/// Addresses of this phone, Wi-Fi first.
Future<List<_LanPrefix>> _phoneLanPrefixes() async {
  final wifi = <_LanPrefix>[];
  final other = <_LanPrefix>[];
  try {
    final ifaces = await NetworkInterface.list(
      includeLoopback: false,
      type: InternetAddressType.IPv4,
    );
    for (final iface in ifaces) {
      final wifiIface = _wifiInterface(iface.name);
      for (final addr in iface.addresses) {
        final ip = addr.address;
        if (!_privateIpv4(ip) || ip.startsWith('169.254.')) continue;
        final parts = ip.split('.');
        final last = int.tryParse(parts[3]);
        if (last == null) continue;
        final prefix = _LanPrefix('${parts[0]}.${parts[1]}.${parts[2]}', last);
        (wifiIface ? wifi : other).add(prefix);
      }
    }
  } catch (_) {}
  if (wifi.isNotEmpty) return wifi;
  if (other.isNotEmpty) return other;
  return const [
    _LanPrefix('192.168.1', 105, skipOwn: false),
  ];
}

/// This phone's own Wi-Fi address, for the find-device card.
Future<String> phoneAddressLabel() async {
  final prefixes = await _phoneLanPrefixes();
  final real = prefixes.where((p) => p.skipOwn).toList();
  if (real.isEmpty) return '';
  return real.map((p) => '${p.prefix}.${p.nearLast}').join(', ');
}

/// Look for the Thunder device on the same Wi-Fi as this phone.
Future<String?> scanSameNetwork({
  String visionId = '',
  List<_LanPrefix>? prefixes,
}) async {
  if (Platform.environment.containsKey('FLUTTER_TEST')) return null;
  final list = prefixes ?? await _phoneLanPrefixes();
  final seen = <String>{};
  for (final prefix in list) {
    if (!seen.add(prefix.prefix)) continue;
    debugPrint('Thunder scanning ${prefix.prefix}.*');
    final hit = await _scanPrefix(prefix, visionId: visionId);
    if (hit != null) return hit;
  }
  return null;
}

Future<String?> _scanPrefix(_LanPrefix prefix, {required String visionId}) async {
  final wantId = visionId.startsWith('VN-');
  if (prefix.prefix == '192.168.1') {
    final direct = await _probeHost(null, '192.168.1.105', loud: true);
    if (direct != null) return direct.url;
  }
  final client = http.Client();
  try {
    final hosts = _scanHostOrder(prefix.nearLast)
        .where((n) => !prefix.skipOwn || n != prefix.nearLast)
        .toList();
    const width = 12;
    for (var i = 0; i < hosts.length; i += width) {
      final end = i + width > hosts.length ? hosts.length : i + width;
      final batch = hosts.sublist(i, end);
      final hits = await Future.wait(
        batch.map((n) => _probeHost(client, '${prefix.prefix}.$n')),
      );
      _Hit? other;
      for (final hit in hits) {
        if (hit == null) continue;
        if (!wantId || hit.visionId == visionId) return hit.url;
        other ??= hit;
      }
      // The phone may still have an older device id saved. One Thunder box
      // on this Wi-Fi is the one to use.
      if (other != null) return other.url;
    }
  } finally {
    client.close();
  }
  return null;
}

class _Hit {
  const _Hit(this.url, this.visionId);
  final String url;
  final String visionId;
}

Future<_Hit?> _probeHost(
  http.Client? client,
  String host, {
  bool loud = false,
}) async {
  if (isCameraSideHost(host)) return null;
  final own = client ?? http.Client();
  try {
    final res = await own
        .get(Uri.parse('http://$host:8080/api/device'))
        .timeout(Duration(milliseconds: loud ? 2500 : 900));
    if (res.statusCode != 200) {
      if (loud) debugPrint('Thunder $host HTTP ${res.statusCode}');
      return null;
    }
    final raw = jsonDecode(res.body);
    if (raw is! Map) return null;
    final id = raw['vision_id'];
    if (id is! String || !id.startsWith('VN-')) return null;
    debugPrint('Thunder found $host $id');
    return _Hit('http://$host:8080', id);
  } catch (e) {
    if (loud) debugPrint('Thunder $host no answer: $e');
    return null;
  } finally {
    if (client == null) own.close();
  }
}

/// True when the host is a dotted IPv4 address (stable on farm Wi-Fi).
/// `.local` mDNS names often fail later on Android ("Failed host lookup").
bool looksLikeLanIpUrl(String url) {
  final uri = Uri.tryParse(normalizeCubieBaseUrl(url));
  if (uri == null || uri.host.isEmpty) return false;
  return RegExp(r'^\d{1,3}(\.\d{1,3}){3}$').hasMatch(uri.host);
}

/// Point the app at a URL that just answered, preferring the farm network.
/// A 192.168.4.1 answer means the box is on its own Thunder Wi-Fi.
/// mDNS (`.local`) may work once — use it now, but never persist it as the
/// farm address; the device IP from `/api/status` becomes the durable URL.
Future<void> useReachableUrl(
  String url, {
  required ConnectionConfig conn,
  required ConnectionNotifier notifier,
}) async {
  if (url.contains('192.168.4.1')) {
    await notifier.useCubieHotspot();
    return;
  }
  if (looksLikeLanIpUrl(url)) {
    final previous = Uri.tryParse(conn.farmLanUrl ?? '')?.host;
    final found = Uri.tryParse(normalizeCubieBaseUrl(url))?.host;
    final staleName = previous != null && previous.isNotEmpty && previous != found;
    await notifier.saveFarmLan(
      lanUrl: url,
      ssid: staleName ? null : conn.farmSsid,
      clearSsid: staleName,
    );
    await notifier.useFarmLan();
    return;
  }
  await notifier.setBaseUrl(url, mode: ConnectionMode.lan);
}

/// Tell Cubie to leave farm Wi‑Fi and bring `axonyx` back, then point the app
/// at 192.168.4.1. Must call forget **before** switching off the farm URL.
Future<bool> restoreCubieHotspot({
  required ConnectionConfig conn,
  required ConnectionNotifier notifier,
  required ThunderApi Function() api,
}) async {
  Future<bool> forget() async {
    try {
      await api().forgetWifi();
      return true;
    } catch (_) {
      return false;
    }
  }

  var ok = await forget();
  if (!ok &&
      conn.farmLanUrl != null &&
      conn.farmLanUrl!.isNotEmpty &&
      conn.baseUrl != conn.farmLanUrl) {
    await notifier.useFarmLan();
    await Future<void>.delayed(const Duration(milliseconds: 80));
    ok = await forget();
  }
  await notifier.useCubieHotspot();
  return ok;
}
