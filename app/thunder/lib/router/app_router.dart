import 'dart:async';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../providers/setup_provider.dart';
import '../screens/account_overview_screen.dart';
import '../screens/add_guns_screen.dart';
import '../screens/birds_screen.dart';
import '../screens/dashboard_screen.dart';
import '../screens/devices_screen.dart';
import '../screens/discover_guns_screen.dart';
import '../screens/gun_config_screen.dart';
import '../screens/live_stream_screen.dart';
import '../screens/login_screen.dart';
import '../screens/operator_name_screen.dart';
import '../screens/qr_scan_screen.dart';
import '../screens/secret_entry_screen.dart';
import '../screens/splash_screen.dart';
import '../screens/terms_screen.dart';
import '../screens/subscription_screen.dart';
import '../screens/vision_confirm_screen.dart';
import '../screens/wifi_guide_screen.dart';
import '../services/google_auth.dart';

class _AuthRefresh extends ChangeNotifier {
  _AuthRefresh() {
    if (!GoogleAuth.usesLiveFirebase) return;
    _sub = FirebaseAuth.instance.authStateChanges().listen((_) {
      notifyListeners();
    });
  }

  StreamSubscription<User?>? _sub;

  @override
  void dispose() {
    _sub?.cancel();
    super.dispose();
  }
}

final appRouterProvider = Provider<GoRouter>((ref) {
  final refresh = _AuthRefresh();
  ref.onDispose(refresh.dispose);
  return GoRouter(
    initialLocation: '/',
    refreshListenable: refresh,
    redirect: (context, state) {
      final setup = ref.read(setupProvider);
      final loc = state.matchedLocation;
      if (!setup.termsAccepted && (setup.ready || loc == '/terms')) {
        if (loc == '/' || loc == '/terms') return null;
        if (setup.ready) return '/terms';
      }
      if (setup.ready && setup.termsAccepted && loc == '/terms') {
        if (GoogleAuth.ready && GoogleAuth.signedInUid == null) return '/login';
        return homeForSetup(setup);
      }
      if (GoogleAuth.ready) {
        final signedIn = GoogleAuth.signedInUid != null;
        if (!signedIn && loc != '/' && loc != '/login' && loc != '/terms') {
          return '/login';
        }
        if (signedIn && loc == '/login') {
          if (!setup.setupComplete &&
              setup.accountLookup == AccountLookup.idle) {
            return '/account';
          }
          return homeForSetup(setup);
        }
      }
      if (loc == '/lock-test') return '/config';
            if (loc == '/guns' || loc == '/discover-guns' || loc == '/scan-gun') {
        return setup.setupComplete ? '/dashboard' : '/wifi';
      }
      if (setup.setupComplete && loc != '/dashboard') {
        const afterSetup = {
          '/dashboard',
          '/gun-params',
          '/config',
          '/live',
          '/birds',
          '/subscription',
          '/secret',
          '/devices',
          '/account',
        };
        // Production is 4G-only — permanently drop farm Wi-Fi / LAN connection screens.
        if (loc == '/connection' || loc == '/farm-wifi') return '/dashboard';
        if (afterSetup.contains(loc)) return null;
        if (setup.addingDevice &&
            (loc == '/wifi' ||
                loc == '/scan' ||
                loc == '/secret' ||
                loc == '/name' ||
                loc == '/vision')) {
          return null;
        }
        if (setup.reconfiguringGuns && loc == '/config') return null;
        const setupRoutes = [
          '/',
          '/wifi',
          '/scan',
          '/secret',
          '/name',
          '/vision',
        ];
        if (setupRoutes.contains(loc)) {
          return '/dashboard';
        }
      }
      return null;
    },
    routes: [
      GoRoute(path: '/', builder: (_, __) => const SplashScreen()),
      GoRoute(path: '/terms', builder: (_, __) => const TermsScreen()),
      GoRoute(path: '/login', builder: (_, __) => const LoginScreen()),
      GoRoute(path: '/account', builder: (_, __) => const AccountOverviewScreen()),
      GoRoute(path: '/wifi', builder: (_, __) => const WifiGuideScreen()),
      GoRoute(
        path: '/scan',
        builder: (_, __) => const QrScanScreen(scanMode: ScanMode.vision),
      ),
      GoRoute(path: '/secret', builder: (_, __) => const SecretEntryScreen()),
      GoRoute(path: '/name', builder: (_, __) => const OperatorNameScreen()),
      GoRoute(path: '/vision', builder: (_, __) => const VisionConfirmScreen()),
      GoRoute(path: '/guns', builder: (_, __) => const AddGunsScreen()),
      GoRoute(
        path: '/discover-guns',
        builder: (_, __) => const DiscoverGunsScreen(),
      ),
      GoRoute(
        path: '/scan-gun',
        builder: (_, __) => const QrScanScreen(scanMode: ScanMode.gun),
      ),
      GoRoute(path: '/config', builder: (_, __) => const GunConfigScreen()),
      GoRoute(
        path: '/gun-params',
        builder: (_, __) => const GunConfigScreen(),
      ),
      GoRoute(path: '/dashboard', builder: (_, __) => const DashboardScreen()),
      GoRoute(path: '/devices', builder: (_, __) => const DevicesScreen()),
      GoRoute(path: '/live', builder: (_, __) => const LiveStreamScreen()),
      GoRoute(path: '/birds', builder: (_, __) => const BirdsScreen()),
      GoRoute(
        path: '/subscription',
        builder: (_, __) => const SubscriptionScreen(),
      ),
    ],
  );
});
