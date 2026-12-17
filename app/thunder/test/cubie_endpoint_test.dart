import 'package:axonyx_thunder/services/cubie_endpoint.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('cleartext is limited to Cubie LAN and hotspot hosts', () {
    expect(allowsCubieBaseUrl('http://192.168.4.1:8080'), isTrue);
    expect(allowsCubieBaseUrl('http://10.1.2.3:8080'), isTrue);
    expect(allowsCubieBaseUrl('http://172.16.0.4:8080'), isTrue);
    expect(allowsCubieBaseUrl('http://cubie.local:8080'), isTrue);
    expect(allowsCubieBaseUrl('http://127.0.0.1:8080'), isTrue);
    expect(allowsCubieBaseUrl('https://billing.axonyxquantum.com'), isTrue);
    expect(allowsCubieBaseUrl('http://billing.axonyxquantum.com'), isFalse);
    expect(allowsCubieBaseUrl('http://8.8.8.8:8080'), isFalse);
    expect(allowsCubieBaseUrl(''), isFalse);
  });
}
