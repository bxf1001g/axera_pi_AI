import 'package:axonyx_thunder/screens/add_guns_screen.dart';
import 'package:axonyx_thunder/screens/terms_screen.dart';
import 'package:axonyx_thunder/storage/secure_creds.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('Gun ID field stays on screen in landscape', (tester) async {
    tester.view.physicalSize = const Size(800, 360);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(const MaterialApp(home: AddGunDialog()));

    expect(find.text('Gun ID'), findsOneWidget);
    final field = tester.getRect(find.byType(TextField));
    expect(field.top, greaterThanOrEqualTo(0));
    expect(field.bottom, lessThanOrEqualTo(360));
    expect(find.text('ADD'), findsOneWidget);
    expect(find.text('CANCEL'), findsOneWidget);
  });

  testWidgets('Gun ID field stays above the keyboard', (tester) async {
    tester.view.physicalSize = const Size(800, 360);
    tester.view.devicePixelRatio = 1;
    tester.view.viewInsets = const FakeViewPadding(bottom: 180);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetViewInsets);

    await tester.pumpWidget(const MaterialApp(home: AddGunDialog()));

    final field = tester.getRect(find.byType(TextField));
    expect(field.bottom, lessThanOrEqualTo(360 - 180));
  });

  testWidgets('terms page lists the farmer clauses and blocks until accept', (
    tester,
  ) async {
    SecureCreds.useMemoryForTests();
    addTearDown(SecureCreds.resetForTests);
    SharedPreferences.setMockInitialValues({});

    await tester.pumpWidget(
      const ProviderScope(child: MaterialApp(home: TermsScreen())),
    );

    expect(find.text('Terms and conditions'), findsWidgets);
    for (final clause in termsClauses) {
      await tester.scrollUntilVisible(
        find.text(clause),
        80,
        scrollable: find.byType(Scrollable).first,
      );
      expect(find.text(clause), findsOneWidget);
    }
    final button = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, 'ACCEPT'),
    );
    expect(button.onPressed, isNull);

    await tester.tap(find.byType(Checkbox));
    await tester.pump();
    final enabled = tester.widget<FilledButton>(
      find.widgetWithText(FilledButton, 'ACCEPT'),
    );
    expect(enabled.onPressed, isNotNull);
  });

  testWidgets('terms accept stays on screen in landscape', (tester) async {
    tester.view.physicalSize = const Size(800, 360);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      const ProviderScope(child: MaterialApp(home: TermsScreen())),
    );

    expect(tester.takeException(), isNull);
    expect(find.text('I accept these terms'), findsOneWidget);
    final accept = tester.getRect(find.widgetWithText(FilledButton, 'ACCEPT'));
    expect(accept.top, greaterThanOrEqualTo(0));
    expect(accept.bottom, lessThanOrEqualTo(360));
  });
}
