import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:axonyx_thunder/app.dart';
import 'package:axonyx_thunder/storage/secure_creds.dart';
import 'package:axonyx_thunder/widgets/settings_sheet.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('Axonyx Thunder splash renders', (WidgetTester tester) async {
    SecureCreds.useMemoryForTests();
    addTearDown(SecureCreds.resetForTests);
    SharedPreferences.setMockInitialValues({});
    await tester.pumpWidget(
      const ProviderScope(child: AxonyxThunderApp()),
    );
    await tester.pump();
    expect(find.text('AXONYX THUNDER'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    await tester.pump(const Duration(seconds: 1));
    expect(find.text('Terms and conditions'), findsWidgets);
    expect(find.text('I accept these terms'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('dashboard loads without Ref/bool null crash',
      (WidgetTester tester) async {
    SecureCreds.useMemoryForTests();
    addTearDown(SecureCreds.resetForTests);
    SharedPreferences.setMockInitialValues({
      'terms_accepted_v2': true,
      'setup_complete': true,
      'conn_use_mock': true,
      'operator_name': 'Test',
      'vision_node': jsonEncode({
        'id': 'VN-34DCEAE0',
        'model': 'ThunderXe1',
        'cameraCount': 2,
        'linked': true,
      }),
    });
    await tester.pumpWidget(
      const ProviderScope(child: AxonyxThunderApp()),
    );
    await tester.pump();
    await tester.pump(const Duration(seconds: 5));
    await tester.pump(const Duration(milliseconds: 400));
    expect(tester.takeException(), isNull);
    expect(find.textContaining("type 'Null'"), findsNothing);
    expect(find.text('DISARMED'), findsOneWidget);
    expect(find.text('LIVE CAMERA'), findsOneWidget);

    await tester.tap(find.byIcon(Icons.settings_outlined));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('Sign out'), findsOneWidget);
    expect(find.text('My devices'), findsOneWidget);
    expect(find.text('Subscription'), findsOneWidget);
    expect(find.text('Device code'), findsOneWidget);
    final sheetTop = tester.getTopLeft(find.byType(BottomSheet)).dy;
    final screen = tester.getSize(find.byType(Scaffold).first).height;
    expect(sheetTop, lessThan(screen),
        reason: 'sheetTop=$sheetTop screen=$screen');
    final signOut = tester.getRect(find.text('Sign out'));
    expect(signOut.bottom, lessThanOrEqualTo(screen));
    expect(find.text('EDIT PARAMS', skipOffstage: false), findsNothing);
    expect(
      find.text('EDIT GUN PARAMETERS', skipOffstage: false),
      findsNothing,
    );
  });

  testWidgets('settings Sign out stays above the system bar in landscape', (
    WidgetTester tester,
  ) async {
    SecureCreds.useMemoryForTests();
    addTearDown(SecureCreds.resetForTests);
    SharedPreferences.setMockInitialValues({
      'terms_accepted_v2': true,
      'setup_complete': true,
      'conn_use_mock': true,
      'operator_name': 'Test',
      'vision_node': jsonEncode({
        'id': 'VN-34DCEAE0',
        'model': 'ThunderXe1',
        'cameraCount': 2,
        'linked': true,
      }),
    });
    tester.view.physicalSize = const Size(800, 360);
    tester.view.devicePixelRatio = 1;
    tester.view.viewPadding = const FakeViewPadding(bottom: 48);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetViewPadding);

    await tester.pumpWidget(const ProviderScope(child: AxonyxThunderApp()));
    await tester.pump();
    await tester.pump(const Duration(seconds: 5));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.tap(find.byIcon(Icons.settings_outlined));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));

    expect(find.text('Sign out'), findsOneWidget);
    await tester.ensureVisible(find.text('Sign out'));
    await tester.pump();
    final screen = tester.getSize(find.byType(MaterialApp)).height;
    final signOut = tester.getRect(find.text('Sign out'));
    final iconPad = MediaQuery.viewPaddingOf(
      tester.element(find.byIcon(Icons.settings_outlined)),
    );
    final sheetPad = MediaQuery.viewPaddingOf(
      tester.element(find.text('Sign out')),
    );
    final listRect = tester.getRect(find.byKey(SettingsSheet.sheetKey));
    expect(
      signOut.bottom,
      lessThanOrEqualTo(screen - 48),
      reason:
          'signOut=$signOut list=$listRect screen=$screen iconPad=$iconPad sheetPad=$sheetPad',
    );
  });
}
