import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../providers/connection_provider.dart';
import '../providers/setup_provider.dart';
import '../services/google_auth.dart';
import '../theme/thunder_theme.dart';

class SplashScreen extends ConsumerStatefulWidget {
  const SplashScreen({super.key});

  @override
  ConsumerState<SplashScreen> createState() => _SplashScreenState();
}

class _SplashScreenState extends ConsumerState<SplashScreen>
    with SingleTickerProviderStateMixin {
  late final AnimationController _fade;

  @override
  void initState() {
    super.initState();
    _fade = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 800),
    )..forward();
    Future<void>.delayed(const Duration(milliseconds: 1200), () async {
      if (!mounted) return;
      for (var i = 0; i < 25; i++) {
        if (ref.read(setupProvider).ready) break;
        await Future<void>.delayed(const Duration(milliseconds: 80));
        if (!mounted) return;
      }
      if (!ref.read(setupProvider).termsAccepted) {
        context.go('/terms');
        return;
      }
      if (GoogleAuth.ready && GoogleAuth.currentUser == null) {
        context.go('/login');
        return;
      }
      if (GoogleAuth.ready && GoogleAuth.currentUser != null) {
        await ref.read(setupProvider.notifier).restoreFromCloud(
              onRemote: (claim) => applyClaimedRemote(
                ref.read(connectionProvider.notifier),
                claim,
              ),
            );
        if (!mounted) return;
      }
      context.go(homeForSetup(ref.read(setupProvider)));
    });
  }

  @override
  void dispose() {
    _fade.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: ThunderColors.burgundy,
      body: FadeTransition(
        opacity: _fade,
        child: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 88,
                height: 88,
                decoration: BoxDecoration(
                  border: Border.all(color: Colors.white24, width: 2),
                  borderRadius: BorderRadius.circular(12),
                ),
                child: const Icon(
                  Icons.bolt,
                  size: 48,
                  color: Colors.white,
                ),
              ),
              const SizedBox(height: 24),
              const Text(
                'AXONYX THUNDER',
                style: TextStyle(
                  color: Colors.white,
                  fontSize: 22,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 3,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                'THUNDER XE1 · CROP PROTECTION',
                style: labelCaps(context, color: Colors.white60),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
