import 'dart:io';
import 'dart:typed_data';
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

    expect(find.text('Terms and conditions'), findsOneWidget);
    expect(find.text('Thunder Xe1'), findsWidgets);
    for (final point in termsPoints) {
      expect(find.text(point.title), findsOneWidget);
    }
    expect(find.text(termsConsentHelp), findsOneWidget);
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

    await tester.ensureVisible(find.byType(Checkbox));
    await tester.pump();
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
          child: MaterialApp(
            theme: buildThunderTheme(),
            builder: (context, child) {
              return MediaQuery(
                data: MediaQuery.of(context).copyWith(
                  textScaler: const TextScaler.linear(2),
                ),
                child: child ?? const SizedBox.shrink(),
              );
            },
            home: const TermsScreen(),
          ),
        ),
      );
      await tester.pump();
    }

    await pumpAt(const Size(390, 844));
    expect(tester.takeException(), isNull);
    await tester.scrollUntilVisible(find.text(termsClauses.last), 400);
    await tester.scrollUntilVisible(
        find.widgetWithText(FilledButton, 'ACCEPT'), 400);
    expect(tester.takeException(), isNull);

    await pumpAt(const Size(844, 390));
    expect(tester.takeException(), isNull);
    expect(find.text('Farm use'), findsOneWidget);
    expect(find.text('Weather'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.widgetWithText(FilledButton, 'ACCEPT'),
      200,
    );
    await tester.pumpAndSettle();
    expect(find.text('I accept these terms'), findsOneWidget);
    expect(
      find.widgetWithText(FilledButton, 'ACCEPT').hitTestable(),
      findsOneWidget,
    );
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

  testWidgets('terms renders for portrait and landscape review',
      (tester) async {
    SecureCreds.useMemoryForTests();
    addTearDown(SecureCreds.resetForTests);
    SharedPreferences.setMockInitialValues({});
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.runAsync(loadReviewFont);

    const dir =
        r'C:\Users\Axonyx\AppData\Local\Cursor\AgentStores\cursor_agent_stores\bc-236ef71f-3ba2-4a8a-b55a-cad79d0c2d4c\files\media';

    Future<void> shoot(Size size, String name) async {
      tester.view.physicalSize = size;
      final key = GlobalKey();
      await tester.pumpWidget(
        ProviderScope(
          child: MaterialApp(
            debugShowCheckedModeBanner: false,
            theme: reviewTheme(),
            home: RepaintBoundary(
              key: key,
              child: const TermsScreen(),
            ),
          ),
        ),
      );
      await tester.pump();
      expect(tester.takeException(), isNull);
      for (final point in termsPoints) {
        for (final label in [point.title, point.body]) {
          final rect = tester.getRect(find.text(label));
          expect(rect.top, greaterThanOrEqualTo(0), reason: label);
          expect(rect.bottom, lessThanOrEqualTo(size.height), reason: label);
          expect(rect.right, lessThanOrEqualTo(size.width), reason: label);
        }
      }
      final weather = tester.getRect(find.text(termsClauses.last));
      final accept =
          tester.getRect(find.widgetWithText(FilledButton, 'ACCEPT'));
      expect(
        accept.top - weather.bottom,
        lessThan(220),
        reason: 'consent sits far below the weather section',
      );
      expect(find.text(termsConsentHelp), findsOneWidget);
      final sample = tester.getRect(find.text(termsClauses[1]));
      final boundary =
          tester.renderObject(find.byKey(key)) as RenderRepaintBoundary;
      await tester.runAsync(() async {
        final image = await boundary.toImage(pixelRatio: 1);
        final raw = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
        final png = await image.toByteData(format: ui.ImageByteFormat.png);
        expect(raw, isNotNull);
        expect(png, isNotNull);
        final longest = _longestBlackRun(
          raw!.buffer.asUint8List(),
          image.width,
          image.height,
          sample,
        );
        expect(longest, greaterThan(0));
        expect(
          longest,
          lessThan(10),
          reason: 'text still looks like the Ahem block font (run $longest)',
        );
        final file = File('$dir${Platform.pathSeparator}$name');
        await file.parent.create(recursive: true);
        await file.writeAsBytes(png!.buffer.asUint8List(), flush: true);
      });
    }

    await shoot(const Size(390, 844), 'terms-portrait.png');
    await shoot(const Size(844, 390), 'terms-landscape.png');
  });
}

const reviewFamily = 'ReviewSans';

Future<void> loadReviewFont() async {
  await ui.loadFontFromList(
    File(r'C:\Windows\Fonts\segoeui.ttf').readAsBytesSync(),
    fontFamily: reviewFamily,
  );
  await ui.loadFontFromList(
    File(r'C:\Windows\Fonts\segoeuib.ttf').readAsBytesSync(),
    fontFamily: reviewFamily,
  );
}

ThemeData reviewTheme() {
  final base = buildThunderTheme();
  const fallback = <String>[reviewFamily];
  TextStyle withFamily(TextStyle? style) {
    return (style ?? const TextStyle()).copyWith(
      fontFamily: reviewFamily,
      fontFamilyFallback: fallback,
    );
  }

  return base.copyWith(
    textTheme: base.textTheme.apply(
      fontFamily: reviewFamily,
      fontFamilyFallback: fallback,
    ),
    primaryTextTheme: base.primaryTextTheme.apply(
      fontFamily: reviewFamily,
      fontFamilyFallback: fallback,
    ),
    appBarTheme: base.appBarTheme.copyWith(
      titleTextStyle: withFamily(base.appBarTheme.titleTextStyle).copyWith(
        color: Colors.white,
        fontSize: 20,
        fontWeight: FontWeight.w600,
      ),
    ),
  );
}

int _longestBlackRun(Uint8List rgba, int width, int height, Rect rect) {
  final left = rect.left.floor().clamp(0, width - 1);
  final right = rect.right.ceil().clamp(0, width);
  final top = rect.top.floor().clamp(0, height - 1);
  final bottom = rect.bottom.ceil().clamp(0, height);
  var longest = 0;
  for (var y = top; y < bottom; y++) {
    var run = 0;
    for (var x = left; x < right; x++) {
      final i = (y * width + x) * 4;
      final black = rgba[i] < 40 && rgba[i + 1] < 40 && rgba[i + 2] < 40;
      if (black) {
        run++;
        if (run > longest) longest = run;
      } else {
        run = 0;
      }
    }
  }
  return longest;
}
