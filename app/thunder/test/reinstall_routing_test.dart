import 'package:axonyx_thunder/app.dart';
import 'package:axonyx_thunder/providers/setup_provider.dart';
import 'package:axonyx_thunder/services/account_catalog.dart';
import 'package:axonyx_thunder/services/google_auth.dart';
import 'package:axonyx_thunder/storage/secure_creds.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

class FakeAccountCatalog implements AccountCatalog {
  String? uid;
  List<OwnedDevice> devices = const [];
  bool fail = false;

  @override
  String? get signedInUid => uid;

  @override
  Future<List<OwnedDevice>> loadOwned(String requested) async {
    if (fail) throw const AccountCatalogException('down');
    if (uid != requested) {
      throw const AccountCatalogException('mismatch');
    }
    return devices;
  }
}

OwnedDevice box(String id, String name) {
  return OwnedDevice(
    deviceId: id,
    operatorName: name,
    updatedAt: DateTime.utc(2026, 12, 1),
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SecureCreds.useMemoryForTests();
    SharedPreferences.setMockInitialValues({});
  });

  tearDown(() {
    GoogleAuth.debugClearProbe();
    SecureCreds.resetForTests();
  });

  testWidgets(
      'fresh install still opens terms, then login when nobody is signed in', (
    tester,
  ) async {
    GoogleAuth.debugInstallProbe(ready: true);
    final fake = FakeAccountCatalog();
    await _pumpApp(tester, fake);
    await _pastSplash(tester);
    expect(
      find.text('Terms and conditions'),
      findsOneWidget,
      reason: _visibleText(tester),
    );
    expect(find.text('Continue with Google'), findsNothing);

    await _acceptTerms(tester);
    expect(find.text('Continue with Google'), findsOneWidget);
    expect(find.text('Read only'), findsNothing);
  });

  testWidgets('a returning sign-in opens the read-only account dashboard', (
    tester,
  ) async {
    final fake = FakeAccountCatalog()
      ..uid = 'user-a'
      ..devices = [box('VN-AAAA1111', 'North field')];
    GoogleAuth.debugInstallProbe(ready: true, uid: 'user-a');
    await _pumpApp(tester, fake);
    await _pastSplash(tester);
    expect(find.text('North field'), findsNothing);

    await _acceptTerms(tester);
    expect(find.text('North field'), findsOneWidget);
    expect(find.text('VN-AAAA1111'), findsOneWidget);
    expect(find.text('1 box saved on this Google account.'), findsOneWidget);
    expect(find.text('Read only'), findsOneWidget);
    expect(
      find.text(
        'Controls are off on this phone. This phone does not have the device code.',
      ),
      findsOneWidget,
    );
    expect(find.byType(RadioListTile<String>), findsNothing);
    expect(find.text('ARM'), findsNothing);
    expect(find.text('FIRE'), findsNothing);
  });

  testWidgets('an empty account and a failed load stay on the account route', (
    tester,
  ) async {
    final fake = FakeAccountCatalog()
      ..uid = 'user-a'
      ..fail = true;
    GoogleAuth.debugInstallProbe(ready: true, uid: 'user-a');
    await _pumpApp(tester, fake);
    await _pastSplash(tester);
    await _acceptTerms(tester);
    expect(
      find.text('Could not load the boxes on this account.'),
      findsOneWidget,
    );

    fake
      ..fail = false
      ..devices = const [];
    await tester.tap(find.text('TRY AGAIN'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 200));
    expect(
      find.text('No Thunder boxes are saved on this Google account.'),
      findsOneWidget,
    );
    expect(find.text('Read only'), findsNothing);
  });

  testWidgets('sign-out then another account replaces the dashboard', (
    tester,
  ) async {
    final fake = FakeAccountCatalog()
      ..uid = 'user-a'
      ..devices = [box('VN-AAAA1111', 'North field')];
    GoogleAuth.debugInstallProbe(ready: true, uid: 'user-a');
    GoogleAuth.debugSignIn = () async {
      fake
        ..uid = 'user-b'
        ..devices = [box('VN-BBBB2222', 'South field')];
      GoogleAuth.debugInstallProbe(ready: true, uid: 'user-b');
    };
    await _pumpApp(tester, fake);
    await _pastSplash(tester);
    await _acceptTerms(tester);
    expect(find.text('North field'), findsOneWidget);

    await tester.tap(find.text('Sign out'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.text('Continue with Google'), findsOneWidget);
    expect(find.text('North field'), findsNothing);
    expect(find.text('VN-AAAA1111'), findsNothing);

    await tester.tap(find.text('Continue with Google'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('South field'), findsOneWidget);
    expect(find.text('VN-BBBB2222'), findsOneWidget);
    expect(find.text('North field'), findsNothing);
    expect(find.text('VN-AAAA1111'), findsNothing);
    expect(find.text('Read only'), findsOneWidget);
  });
}

Future<void> _pumpApp(WidgetTester tester, AccountCatalog catalog) async {
  await tester.pumpWidget(
    ProviderScope(
      overrides: [accountCatalogProvider.overrideWithValue(catalog)],
      child: const AxonyxThunderApp(),
    ),
  );
}

Future<void> _pastSplash(WidgetTester tester) async {
  await tester.pump();
  for (var i = 0; i < 16; i++) {
    await tester.pump(const Duration(milliseconds: 400));
    if (find.text('Terms and conditions').evaluate().isNotEmpty) return;
  }
}

String _visibleText(WidgetTester tester) {
  return tester
      .widgetList<Text>(find.byType(Text))
      .map((text) => text.data ?? text.textSpan?.toPlainText() ?? '')
      .join(' | ');
}

Future<void> _acceptTerms(WidgetTester tester) async {
  expect(
    find.text('I accept these terms'),
    findsOneWidget,
    reason: _visibleText(tester),
  );
  await tester.ensureVisible(find.byType(Checkbox));
  await tester.pump();
  await tester.tap(find.byType(Checkbox));
  await tester.pump();
  await tester.ensureVisible(find.text('ACCEPT'));
  await tester.pump();
  await tester.tap(find.text('ACCEPT'));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
}
