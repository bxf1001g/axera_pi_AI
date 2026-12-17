import 'dart:io';
import 'dart:ui' as ui;

import 'package:axonyx_thunder/screens/add_guns_screen.dart';
import 'package:axonyx_thunder/screens/login_screen.dart';
import 'package:axonyx_thunder/screens/terms_screen.dart';
import 'package:axonyx_thunder/storage/secure_creds.dart';
import 'package:axonyx_thunder/theme/thunder_theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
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

  testWidgets('terms page survives rotation and large text', (tester) async {
    SecureCreds.useMemoryForTests();
    addTearDown(SecureCreds.resetForTests);
    SharedPreferences.setMockInitialValues({});

    Future<void> pumpAt(Size size) async {
      tester.view.physicalSize = size;
      tester.view.devicePixelRatio = 1;
      await tester.pumpWidget(
        ProviderScope(
          child: MediaQuery(
            data: const MediaQueryData(textScaler: TextScaler.linear(2)),
            child: MaterialApp(
              theme: buildThunderTheme(),
              home: const TermsScreen(),
            ),
          ),
        ),
      );
      await tester.pump();
    }

    await pumpAt(const Size(390, 844));
    expect(tester.takeException(), isNull);
    await tester.scrollUntilVisible(
      find.text(termsClauses.last),
      120,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.scrollUntilVisible(
      find.widgetWithText(FilledButton, 'ACCEPT'),
      80,
      scrollable: find.byType(Scrollable).last,
    );
    expect(tester.takeException(), isNull);

    await pumpAt(const Size(844, 390));
    expect(tester.takeException(), isNull);
    await tester.scrollUntilVisible(
      find.widgetWithText(FilledButton, 'ACCEPT'),
      80,
      scrollable: find.byType(Scrollable).last,
    );
    expect(find.text('I accept these terms'), findsOneWidget);
    expect(tester.takeException(), isNull);

    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
  });

  testWidgets('login stays usable in a short landscape with large text', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 360);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(
      ProviderScope(
        child: MediaQuery(
          data: const MediaQueryData(
            textScaler: TextScaler.linear(2),
            size: Size(800, 360),
          ),
          child: MaterialApp(
            theme: buildThunderTheme(),
            home: const LoginScreen(),
          ),
        ),
      ),
    );
    await tester.pump();
    expect(tester.takeException(), isNull);
    await tester.scrollUntilVisible(
      find.text('Continue with Google'),
      80,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Continue with Google'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('terms renders for portrait and landscape review', (tester) async {
    SecureCreds.useMemoryForTests();
    addTearDown(SecureCreds.resetForTests);
    SharedPreferences.setMockInitialValues({});
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    const dir =
        r'C:\Users\Axonyx\AppData\Local\Cursor\AgentStores\cursor_agent_stores\bc-236ef71f-3ba2-4a8a-b55a-cad79d0c2d4c\files\media';

    Future<void> shoot(Size size, String name) async {
      tester.view.physicalSize = size;
      final key = GlobalKey();
      await tester.pumpWidget(
        ProviderScope(
          child: MaterialApp(
            theme: buildThunderTheme(),
            home: RepaintBoundary(
              key: key,
              child: const TermsScreen(),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(tester.takeException(), isNull);
      final boundary =
          tester.renderObject(find.byKey(key)) as RenderRepaintBoundary;
      await tester.runAsync(() async {
        final image = await boundary.toImage(pixelRatio: 1);
        final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
        expect(bytes, isNotNull);
        final file = File('$dir${Platform.pathSeparator}$name');
        await file.parent.create(recursive: true);
        await file.writeAsBytes(bytes!.buffer.asUint8List(), flush: true);
      });
    }

    await shoot(const Size(390, 844), 'terms-portrait.png');
    await shoot(const Size(844, 390), 'terms-landscape.png');
  });
}
