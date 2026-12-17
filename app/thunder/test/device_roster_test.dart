import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:axonyx_thunder/storage/device_roster.dart';
import 'package:axonyx_thunder/storage/secure_creds.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SecureCreds.useMemoryForTests();
  });

  tearDown(() {
    SecureCreds.resetForTests();
  });

  test('DeviceRoster upsert keeps newest first and finds by id', () async {
    SharedPreferences.setMockInitialValues({});
    await DeviceRoster.upsert(
      const PairedDevice(
        visionId: 'VN-AAAA1111',
        secret: 'CODE-1',
        operatorName: 'A',
        lastUrl: 'http://192.168.1.10:8080',
      ),
    );
    await DeviceRoster.upsert(
      const PairedDevice(
        visionId: 'VN-BBBB2222',
        secret: 'CODE-2',
        lastUrl: 'http://192.168.4.1:8080',
      ),
    );
    await DeviceRoster.upsert(
      const PairedDevice(
        visionId: 'VN-AAAA1111',
        secret: 'CODE-1B',
        operatorName: 'A',
        lastUrl: 'http://192.168.1.36:8080',
      ),
    );
    final prefs = await SharedPreferences.getInstance();
    final stored = prefs.getString(DeviceRoster.key) ?? '';
    expect(stored.contains('CODE-1'), isFalse);
    expect(stored.contains('secret'), isFalse);

    final all = await DeviceRoster.load();
    expect(all.map((d) => d.visionId), ['VN-AAAA1111', 'VN-BBBB2222']);
    expect(all.first.secret, 'CODE-1B');
    expect(all.first.lastUrl, 'http://192.168.1.36:8080');
    expect(all.first.canAutoPair, isTrue);

    final found = await DeviceRoster.find('VN-BBBB2222');
    expect(found?.secret, 'CODE-2');

    final left = await DeviceRoster.remove('VN-AAAA1111');
    expect(left.map((d) => d.visionId), ['VN-BBBB2222']);
  });
}
