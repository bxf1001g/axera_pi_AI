import 'package:axonyx_thunder/theme/thunder_theme.dart';
import 'package:axonyx_thunder/widgets/settings_sheet.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  Future<void> open(
    WidgetTester tester, {
    required Size size,
    double textScale = 1,
    double top = 0,
    double bottom = 0,
    bool signedIn = true,
    VoidCallback? onMyDevices,
    VoidCallback? onSubscription,
    VoidCallback? onDeviceCode,
    VoidCallback? onSignOut,
    VoidCallback? onDeleteAccount,
  }) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1;
    final insets = FakeViewPadding(top: top, bottom: bottom);
    tester.view.padding = insets;
    tester.view.viewPadding = insets;
    await tester.pumpWidget(const SizedBox.shrink());
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPadding);
    addTearDown(tester.view.resetViewPadding);

    await tester.pumpWidget(
      MaterialApp(
        theme: buildThunderTheme(),
        builder: (context, child) {
          return MediaQuery(
            data: MediaQuery.of(context).copyWith(
              textScaler: TextScaler.linear(textScale),
            ),
            child: child ?? const SizedBox.shrink(),
          );
        },
        home: Scaffold(
          body: Builder(
            builder: (context) {
              return Center(
                child: TextButton(
                  onPressed: () {
                    showModalBottomSheet<void>(
                      context: context,
                      isScrollControlled: true,
                      useSafeArea: true,
                      builder: (sheetContext) {
                        return SettingsSheet(
                          accountEmail: signedIn ? 'farmer@example.com' : null,
                          onMyDevices: onMyDevices ?? () {},
                          onSubscription: onSubscription ?? () {},
                          onDeviceCode: onDeviceCode ?? () {},
                          onSignOut: onSignOut ?? () {},
                          onDeleteAccount:
                              signedIn ? (onDeleteAccount ?? () {}) : null,
                        );
                      },
                    );
                  },
                  child: const Text('Open settings'),
                ),
              );
            },
          ),
        ),
      ),
    );
    await tester.tap(find.text('Open settings'));
    await tester.pumpAndSettle();
  }

  Rect sheetRect(WidgetTester tester) {
    return tester.getRect(find.byKey(SettingsSheet.sheetKey));
  }

  testWidgets('portrait settings sheet hugs its rows above the nav inset', (
    tester,
  ) async {
    var devices = 0;
    var subscription = 0;
    var code = 0;
    var signOut = 0;
    var deleted = 0;
    const size = Size(390, 844);
    const bottom = 34.0;
    await open(
      tester,
      size: size,
      top: 47,
      bottom: bottom,
      onMyDevices: () => devices++,
      onSubscription: () => subscription++,
      onDeviceCode: () => code++,
      onSignOut: () => signOut++,
      onDeleteAccount: () => deleted++,
    );

    expect(tester.takeException(), isNull);
    expect(find.text('SETTINGS'), findsOneWidget);
    expect(find.text('My devices'), findsOneWidget);
    expect(find.text('Subscription'), findsOneWidget);
    expect(find.text('Device code'), findsOneWidget);
    expect(find.text('Sign out'), findsOneWidget);
    expect(find.text('farmer@example.com'), findsOneWidget);
    expect(find.text('Delete account'), findsOneWidget);

    final sheet = sheetRect(tester);
    final tile = tester.getRect(
      find.widgetWithText(ListTile, 'Delete account'),
    );
    final gap = sheet.bottom - tile.bottom;
    expect(sheet.top, greaterThanOrEqualTo(47));
    expect(sheet.bottom, lessThanOrEqualTo(size.height));
    expect(sheet.height, lessThan(size.height * 0.65));
    expect(tile.bottom, lessThanOrEqualTo(size.height - bottom));
    expect(
      gap,
      lessThanOrEqualTo(bottom + 20),
      reason: 'gap=$gap sheet=$sheet tile=$tile',
    );

    await tester.tap(find.text('My devices'));
    await tester.tap(find.text('Subscription'));
    await tester.tap(find.text('Device code'));
    await tester.tap(find.text('Sign out'));
    await tester.tap(find.text('Delete account'));
    await tester.pump();
    expect(devices, 1);
    expect(subscription, 1);
    expect(code, 1);
    expect(signOut, 1);
    expect(deleted, 1);
  });

  testWidgets('signed-out settings sheet omits delete account', (tester) async {
    await open(tester, size: const Size(390, 844), bottom: 34, signedIn: false);
    expect(find.text('Leave this Google sign-in'), findsOneWidget);
    expect(find.text('Delete account'), findsNothing);
    final sheet = sheetRect(tester);
    final tile = tester.getRect(find.widgetWithText(ListTile, 'Sign out'));
    expect(sheet.bottom - tile.bottom, lessThanOrEqualTo(34 + 20));
    expect(tester.takeException(), isNull);
  });

  testWidgets('landscape settings sheet scrolls the last row above the inset', (
    tester,
  ) async {
    const size = Size(844, 390);
    const bottom = 48.0;
    await open(tester, size: size, bottom: bottom);
    expect(tester.takeException(), isNull);

    final sheet = sheetRect(tester);
    expect(sheet.bottom, lessThanOrEqualTo(size.height));
    expect(sheet.height, lessThanOrEqualTo(size.height));

    await tester.scrollUntilVisible(
      find.widgetWithText(ListTile, 'Delete account'),
      200,
    );
    await tester.pumpAndSettle();
    final tile = tester.getRect(
      find.widgetWithText(ListTile, 'Delete account'),
    );
    expect(tile.top, greaterThanOrEqualTo(0));
    expect(tile.bottom, lessThanOrEqualTo(size.height - bottom));
    expect(tester.takeException(), isNull);
  });

  testWidgets('settings sheet stays usable with large text', (tester) async {
    Future<void> check(Size size,
        {required double top, required double bottom}) async {
      await open(
        tester,
        size: size,
        textScale: 2,
        top: top,
        bottom: bottom,
      );
      expect(tester.takeException(), isNull);
      await tester.scrollUntilVisible(
        find.widgetWithText(ListTile, 'Delete account'),
        240,
      );
      await tester.pumpAndSettle();
      final sheet = sheetRect(tester);
      final tile = tester.getRect(
        find.widgetWithText(ListTile, 'Delete account'),
      );
      expect(sheet.top, greaterThanOrEqualTo(top));
      expect(sheet.bottom, lessThanOrEqualTo(size.height));
      expect(tile.top, greaterThanOrEqualTo(top));
      expect(
        tile.bottom,
        lessThanOrEqualTo(size.height - bottom),
        reason: 'sheet=$sheet tile=$tile',
      );
      expect(tester.takeException(), isNull);
    }

    await check(const Size(390, 844), top: 47, bottom: 34);
    await check(const Size(844, 390), top: 0, bottom: 48);
  });
}
