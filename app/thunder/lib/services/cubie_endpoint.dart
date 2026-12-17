import 'dart:io';

/// Cleartext is allowed only for the Cubie hotspot, loopback, link-local,
/// and private LAN addresses. Public hosts must use HTTPS.
bool isCubieCleartextHost(String host) {
  final h = host.trim().toLowerCase();
  if (h.isEmpty) return false;
  if (h == 'localhost' || h.endsWith('.local')) return true;
  final ip = InternetAddress.tryParse(h);
  if (ip == null) return false;
  if (ip.type == InternetAddressType.IPv6) {
    return ip.isLoopback || ip.isLinkLocal;
  }
  final raw = ip.rawAddress;
  if (raw.length != 4) return false;
  final a = raw[0];
  final b = raw[1];
  if (a == 10 || a == 127) return true;
  if (a == 192 && b == 168) return true;
  if (a == 172 && b >= 16 && b <= 31) return true;
  if (a == 169 && b == 254) return true;
  return false;
}

/// `https` anywhere, or `http` only to [isCubieCleartextHost].
bool allowsCubieBaseUrl(String baseUrl) {
  final uri = Uri.tryParse(baseUrl.trim());
  if (uri == null || uri.host.isEmpty) return false;
  if (uri.scheme == 'https') return true;
  if (uri.scheme == 'http') return isCubieCleartextHost(uri.host);
  return false;
}
