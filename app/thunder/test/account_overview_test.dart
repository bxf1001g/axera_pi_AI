import 'dart:async';

import 'package:axonyx_thunder/providers/setup_provider.dart';
import 'package:axonyx_thunder/screens/account_overview_screen.dart';
import 'package:axonyx_thunder/services/account_catalog.dart';
import 'package:axonyx_thunder/storage/secure_creds.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

class FakeAccountCatalog implements AccountCatalog {
  String? uid;
  List<OwnedDevice> devices = const [];
  bool fail = false;
  Completer<void>? gate;

  @override
  String? get signedInUid => uid;

  @override
  Future<List<OwnedDevice>> loadOwned(String requested) async {
    final gate = this.gate;
    if (gate != null) await gate.future;
    if (fail) {
      throw const AccountCatalogException('down');
    }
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

  tearDown(SecureCreds.resetForTests);

  test('known boxes route to the account overview and keep setup complete on the dashboard', () async {
    final fake = FakeAccountCatalog()
      ..uid = 'user-a'
      ..devices = [box('VN-AAAA1111', 'North field')];
    final container = ProviderContainer(
      overrides: [accountCatalogProvider.overrideWithValue(fake)],
    );
    addTearDown(container.dispose);
    await _untilReady(container);

    expect(homeForSetup(container.read(setupProvider)), '/wifi');

    await container.read(setupProvider.notifier).loadAccountOverview();
    final ready = container.read(setupProvider);
    expect(ready.accountLookup, AccountLookup.ready);
    expect(ready.accountDevices.single.deviceId, 'VN-AAAA1111');
    expect(ready.selectedAccountDeviceId, 'VN-AAAA1111');
    expect(homeForSetup(ready), '/account');

    fake.devices = const [];
    await container.read(setupProvider.notifier).loadAccountOverview();
    expect(container.read(setupProvider).accountLookup, AccountLookup.empty);
    expect(homeForSetup(container.read(setupProvider)), '/account');

    fake.fail = true;
    await container.read(setupProvider.notifier).loadAccountOverview();
    final failed = container.read(setupProvider);
    expect(failed.accountLookup, AccountLookup.error);
    expect(failed.accountError, 'Could not load the boxes on this account.');
    expect(homeForSetup(failed), '/account');

    expect(
      homeForSetup(
        failed.copyWith(setupComplete: true),
      ),
      '/dashboard',
    );
  });

  test('a late response from the previous account is dropped', () async {
    final fake = FakeAccountCatalog()
      ..uid = 'user-a'
      ..devices = [box('VN-AAAA1111', 'North field')];
    final gate = Completer<void>();
    fake.gate = gate;
    final container = ProviderContainer(
      overrides: [accountCatalogProvider.overrideWithValue(fake)],
    );
    addTearDown(container.dispose);
    await _untilReady(container);

    final first = container.read(setupProvider.notifier).loadAccountOverview();
    await Future<void>.delayed(Duration.zero);
    expect(container.read(setupProvider).accountLookup, AccountLookup.loading);
    expect(container.read(setupProvider).accountUid, 'user-a');

    fake
      ..uid = 'user-b'
      ..gate = null
      ..devices = [box('VN-BBBB2222', 'South field')];
    await container.read(setupProvider.notifier).loadAccountOverview();
    expect(container.read(setupProvider).accountDevices.single.deviceId, 'VN-BBBB2222');
    expect(container.read(setupProvider).accountUid, 'user-b');

    gate.complete();
    await first;
    final after = container.read(setupProvider);
    expect(after.accountUid, 'user-b');
    expect(after.accountDevices.single.deviceId, 'VN-BBBB2222');
    expect(after.accountDevices.any((d) => d.deviceId == 'VN-AAAA1111'), isFalse);
  });

  testWidgets('account screen shows loading, error, empty, and a choice of boxes', (
    tester,
  ) async {
    final fake = FakeAccountCatalog()..uid = 'user-a';
    final gate = Completer<void>();
    fake.gate = gate;
    fake.devices = [box('VN-AAAA1111', 'North field')];

    await tester.pumpWidget(_accountApp(fake));
    await tester.pump();
    expect(find.text('Loading your account'), findsOneWidget);

    fake.fail = true;
    gate.complete();
    await tester.pump();
    await tester.pump();
    expect(find.text('Could not load the boxes on this account.'), findsOneWidget);

    fake
      ..fail = false
      ..devices = const [];
    await tester.tap(find.text('TRY AGAIN'));
    await tester.pump();
    await tester.pump();
    expect(
      find.text('No Thunder boxes are saved on this Google account.'),
      findsOneWidget,
    );

    await tester.tap(find.text('SET UP A BOX'));
    await tester.pump();
    await tester.pump();
    expect(find.text('wifi setup'), findsOneWidget);
  });

  testWidgets('selecting a second box only changes the overview', (tester) async {
    final fake = FakeAccountCatalog()
      ..uid = 'user-a'
      ..devices = [
        box('VN-AAAA1111', 'North field'),
        box('VN-BBBB2222', 'South field'),
      ];
    await tester.pumpWidget(_accountApp(fake));
    await tester.pump();
    await tester.pump();

    expect(find.text('2 boxes saved on this Google account.'), findsOneWidget);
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
    expect(
      tester.widget<Text>(find.byKey(const Key('account-dashboard-title'))).data,
      'North field',
    );

    await tester.tap(find.text('VN-BBBB2222'));
    await tester.pump();
    expect(
      tester.widget<Text>(find.byKey(const Key('account-dashboard-title'))).data,
      'South field',
    );
  });
}

Future<void> _untilReady(ProviderContainer container) async {
  for (var i = 0; i < 20; i++) {
    if (container.read(setupProvider).ready) return;
    await Future<void>.delayed(const Duration(milliseconds: 20));
  }
}

Widget _accountApp(AccountCatalog catalog) {
  final router = GoRouter(
    initialLocation: '/account',
    routes: [
      GoRoute(
        path: '/account',
        builder: (_, __) => const AccountOverviewScreen(),
      ),
      GoRoute(
        path: '/wifi',
        builder: (_, __) => const Scaffold(body: Text('wifi setup')),
      ),
    ],
  );
  return ProviderScope(
    overrides: [accountCatalogProvider.overrideWithValue(catalog)],
    child: MaterialApp.router(routerConfig: router),
  );
}
