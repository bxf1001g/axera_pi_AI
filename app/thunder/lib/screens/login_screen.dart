import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../providers/setup_provider.dart';
import '../services/fleet_directory.dart';
import '../services/google_auth.dart';
import '../theme/thunder_theme.dart';

class LoginScreen extends ConsumerStatefulWidget {
  const LoginScreen({super.key});

  @override
  ConsumerState<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends ConsumerState<LoginScreen> {
  bool _busy = false;
  String? _error;

  Future<void> _signIn() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await GoogleAuth.signInWithGoogle();
      var saved = false;
      try {
        saved = await FleetDirectory.saveSignedInUser();
        if (!ref.read(setupProvider).setupComplete) {
          await ref.read(setupProvider.notifier).loadAccountOverview();
        }
        await _rememberKnownDevices();
      } catch (_) {
        saved = false;
      }
      if (!mounted) return;
      if (!saved) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Signed in. Account details will save when this phone has internet.',
            ),
          ),
        );
      }
      context.go(homeForSetup(ref.read(setupProvider)));
    } catch (error) {
      final message = GoogleAuth.messageFor(error);
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = message.isEmpty ? null : message;
      });
    }
  }

  Future<void> _rememberKnownDevices() async {
    final setup = ref.read(setupProvider);
    await FleetDirectory.rememberDevices(
      FleetDirectory.linksFor(
        vision: setup.visionNode,
        operatorName: setup.operatorName,
        roster: setup.roster,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.viewPaddingOf(context).bottom;
    final short = MediaQuery.sizeOf(context).height < 520;
    return Scaffold(
      backgroundColor: const Color(0xFF2A0A0C),
      body: Container(
        decoration: const BoxDecoration(
          gradient: LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: [Color(0xFF4A1214), Color(0xFF2A0A0C)],
          ),
        ),
        child: LayoutBuilder(
          builder: (context, constraints) {
            final brand = const SafeArea(
              bottom: false,
              child: Padding(
                padding: EdgeInsets.symmetric(horizontal: 24, vertical: 20),
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: _LoginBrand(),
                ),
              ),
            );
            final sheet = Container(
              width: double.infinity,
              decoration: const BoxDecoration(
                color: ThunderColors.paperWhite,
                borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
              ),
              padding: EdgeInsets.fromLTRB(24, 28, 24, 20 + bottom),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Text(
                    'Sign in',
                    style: TextStyle(
                      fontSize: 26,
                      fontWeight: FontWeight.w700,
                      color: ThunderColors.ink,
                    ),
                  ),
                  const SizedBox(height: 6),
                  const Text(
                    'Use the Google account for this farm.',
                    style: TextStyle(
                      fontSize: 15,
                      height: 1.35,
                      color: ThunderColors.textMuted,
                    ),
                  ),
                  const SizedBox(height: 22),
                  _GoogleButton(busy: _busy, onPressed: _signIn),
                  if (_error != null) ...[
                    const SizedBox(height: 14),
                    Text(
                      _error!,
                      style: const TextStyle(
                        color: ThunderColors.danger,
                        fontSize: 14,
                        height: 1.35,
                      ),
                    ),
                  ],
                  const SizedBox(height: 16),
                  const Text(
                    'Mobile data or home Wi-Fi is needed for this step.',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 12,
                      height: 1.35,
                      color: ThunderColors.textMuted,
                    ),
                  ),
                ],
              ),
            );
            if (short || constraints.maxHeight < 520) {
              return SingleChildScrollView(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    brand,
                    sheet,
                  ],
                ),
              );
            }
            return Column(
              children: [
                Expanded(child: Center(child: brand)),
                sheet,
              ],
            );
          },
        ),
      ),
    );
  }
}

class _LoginBrand extends StatelessWidget {
  const _LoginBrand();

  @override
  Widget build(BuildContext context) {
    return const Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          'AXONYX',
          style: TextStyle(
            color: Colors.white,
            fontSize: 34,
            fontWeight: FontWeight.w300,
            letterSpacing: 10,
          ),
        ),
        SizedBox(height: 6),
        Text(
          'THUNDER',
          style: TextStyle(
            color: Colors.white,
            fontSize: 34,
            fontWeight: FontWeight.w800,
            letterSpacing: 10,
          ),
        ),
        SizedBox(height: 18),
        SizedBox(
          width: 36,
          height: 2,
          child: ColoredBox(color: Color(0xFFC0392B)),
        ),
        SizedBox(height: 18),
        Text(
          'CROP PROTECTION',
          style: TextStyle(
            color: Color(0xFFD9BFBB),
            fontSize: 12,
            letterSpacing: 3.2,
            fontWeight: FontWeight.w500,
          ),
        ),
      ],
    );
  }
}

class _GoogleButton extends StatelessWidget {
  const _GoogleButton({required this.busy, required this.onPressed});

  final bool busy;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: 'Continue with Google',
      child: Material(
      color: Colors.white,
      borderRadius: BorderRadius.circular(8),
      child: InkWell(
        onTap: busy ? null : onPressed,
        borderRadius: BorderRadius.circular(8),
        child: Container(
          height: 52,
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(8),
            border: Border.all(color: const Color(0xFFDADCE0)),
          ),
          child: busy
              ? const Center(
                  child: SizedBox(
                    width: 22,
                    height: 22,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                )
              : const Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    _GoogleG(size: 20),
                    SizedBox(width: 12),
                    Text(
                      'Continue with Google',
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w500,
                        color: Color(0xFF3C4043),
                      ),
                    ),
                  ],
                ),
        ),
      ),
    ),
    );
  }
}

/// The standard four-colour Google "G", drawn from its vector outline.
class _GoogleG extends StatelessWidget {
  const _GoogleG({required this.size});

  final double size;

  @override
  Widget build(BuildContext context) {
    return CustomPaint(size: Size.square(size), painter: _GoogleGPainter());
  }
}

class _GoogleGPainter extends CustomPainter {
  static const _parts = <(Color, String)>[
    (
      Color(0xFFEA4335),
      'M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 '
          '14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z',
    ),
    (
      Color(0xFF4285F4),
      'M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 '
          '5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z',
    ),
    (
      Color(0xFFFBBC05),
      'M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19'
          'C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z',
    ),
    (
      Color(0xFF34A853),
      'M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 '
          '2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z',
    ),
  ];

  @override
  void paint(Canvas canvas, Size size) {
    final scale = size.width / 48;
    canvas.save();
    canvas.scale(scale);
    for (final (color, data) in _parts) {
      canvas.drawPath(
        _pathFromData(data),
        Paint()
          ..color = color
          ..isAntiAlias = true,
      );
    }
    canvas.restore();
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

/// Minimal SVG path reader for M, L, H, V, C, S and Z, absolute and relative.
Path _pathFromData(String data) {
  final path = Path();
  final tokens = RegExp(r'[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)')
      .allMatches(data)
      .map((m) => m.group(0)!)
      .toList();
  var i = 0;
  var cmd = '';
  var x = 0.0, y = 0.0;
  var startX = 0.0, startY = 0.0;
  var ctrlX = 0.0, ctrlY = 0.0;

  bool isCommand(String t) => RegExp(r'^[A-Za-z]$').hasMatch(t);
  double next() => double.parse(tokens[i++]);

  while (i < tokens.length) {
    if (isCommand(tokens[i])) cmd = tokens[i++];
    final rel = cmd == cmd.toLowerCase();
    switch (cmd.toUpperCase()) {
      case 'M':
        final nx = next() + (rel ? x : 0);
        final ny = next() + (rel ? y : 0);
        x = nx;
        y = ny;
        startX = x;
        startY = y;
        path.moveTo(x, y);
        ctrlX = x;
        ctrlY = y;
        cmd = rel ? 'l' : 'L';
      case 'L':
        final nx = next() + (rel ? x : 0);
        final ny = next() + (rel ? y : 0);
        x = nx;
        y = ny;
        path.lineTo(x, y);
        ctrlX = x;
        ctrlY = y;
      case 'H':
        x = next() + (rel ? x : 0);
        path.lineTo(x, y);
        ctrlX = x;
        ctrlY = y;
      case 'V':
        y = next() + (rel ? y : 0);
        path.lineTo(x, y);
        ctrlX = x;
        ctrlY = y;
      case 'C':
        final x1 = next() + (rel ? x : 0);
        final y1 = next() + (rel ? y : 0);
        final x2 = next() + (rel ? x : 0);
        final y2 = next() + (rel ? y : 0);
        final nx = next() + (rel ? x : 0);
        final ny = next() + (rel ? y : 0);
        path.cubicTo(x1, y1, x2, y2, nx, ny);
        ctrlX = x2;
        ctrlY = y2;
        x = nx;
        y = ny;
      case 'S':
        final x1 = 2 * x - ctrlX;
        final y1 = 2 * y - ctrlY;
        final x2 = next() + (rel ? x : 0);
        final y2 = next() + (rel ? y : 0);
        final nx = next() + (rel ? x : 0);
        final ny = next() + (rel ? y : 0);
        path.cubicTo(x1, y1, x2, y2, nx, ny);
        ctrlX = x2;
        ctrlY = y2;
        x = nx;
        y = ny;
      case 'Z':
        path.close();
        x = startX;
        y = startY;
        ctrlX = x;
        ctrlY = y;
      default:
        return path;
    }
  }
  return path;
}
