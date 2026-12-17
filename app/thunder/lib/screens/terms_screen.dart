import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../providers/setup_provider.dart';
import '../services/google_auth.dart';
import '../theme/thunder_theme.dart';

/// One titled part of the agreement. The title is a scan label.
class TermsPoint {
  const TermsPoint(this.title, this.body);

  final String title;
  final String body;
}

/// The agreement. The accept line lives in [termsConsentHelp], not here.
const List<TermsPoint> termsPoints = [
  TermsPoint(
    'Farm use',
    'Thunder Xe1 is sold for farm use.',
  ),
  TermsPoint(
    'One-year warranty',
    'The warranty is one year.',
  ),
  TermsPoint(
    'Expected results',
    'The system can reduce bird activity. It does not guarantee 100% bird clearance or crop protection.',
  ),
  TermsPoint(
    'Weather',
    'In fog or heavy rain, the camera may not see birds, so the gun can stop.',
  ),
];

/// Shown beside the checkbox. This is the requirement to accept, not a fifth clause.
const String termsConsentHelp =
    'You must accept these terms before you can continue into the app.';

/// Agreement sentences, in the same order as [termsPoints].
const List<String> termsClauses = [
  'Thunder Xe1 is sold for farm use.',
  'The warranty is one year.',
  'The system can reduce bird activity. It does not guarantee 100% bird clearance or crop protection.',
  'In fog or heavy rain, the camera may not see birds, so the gun can stop.',
];

class TermsScreen extends ConsumerStatefulWidget {
  const TermsScreen({super.key});

  @override
  ConsumerState<TermsScreen> createState() => _TermsScreenState();
}

class _TermsScreenState extends ConsumerState<TermsScreen> {
  bool _accepted = false;
  bool _saving = false;

  Future<void> _continue() async {
    if (!_accepted || _saving) return;
    setState(() => _saving = true);
    await ref.read(setupProvider.notifier).acceptTerms();
    if (!mounted) return;
    final setup = ref.read(setupProvider);
    if (GoogleAuth.ready && GoogleAuth.signedInUid == null) {
      context.go('/login');
      return;
    }
    if (GoogleAuth.ready &&
        GoogleAuth.signedInUid != null &&
        !setup.setupComplete) {
      await ref.read(setupProvider.notifier).loadAccountOverview();
      if (!mounted) return;
    }
    context.go(homeForSetup(ref.read(setupProvider)));
  }

  @override
  Widget build(BuildContext context) {
    final top = MediaQuery.viewPaddingOf(context).top;
    final bottom = MediaQuery.viewPaddingOf(context).bottom;
    return PopScope(
      canPop: false,
      child: Scaffold(
        body: LayoutBuilder(
          builder: (context, constraints) {
            final compact = constraints.maxHeight < 520;
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _TermsHeader(compact: compact, top: top),
                Expanded(
                  child: ListView(
                    // A new scrollable per orientation. Otherwise a portrait
                    // offset past the shorter landscape page leaves a blank list.
                    key: ValueKey<bool>(compact),
                    padding: EdgeInsets.fromLTRB(
                      compact ? 16 : 24,
                      compact ? 8 : 22,
                      compact ? 16 : 24,
                      (compact ? 8 : 16) + bottom,
                    ),
                    children: [
                      _TermsSections(compact: compact),
                      SizedBox(height: compact ? 6 : 18),
                      _AcceptPanel(
                        accepted: _accepted,
                        saving: _saving,
                        compact: compact,
                        onChanged: (value) => setState(() => _accepted = value),
                        onAccept: _continue,
                      ),
                    ],
                  ),
                ),
              ],
            );
          },
        ),
      ),
    );
  }
}

class _TermsHeader extends StatelessWidget {
  const _TermsHeader({required this.compact, required this.top});

  final bool compact;
  final double top;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context).textTheme;
    final product = theme.titleSmall?.copyWith(
      color: Colors.white,
      fontWeight: FontWeight.w700,
      letterSpacing: compact ? 0.4 : 1.6,
    );
    final title = theme.headlineSmall?.copyWith(
      color: Colors.white,
      fontWeight: FontWeight.w700,
      height: 1.15,
    );
    return ColoredBox(
      color: ThunderColors.burgundy,
      child: Padding(
        padding: EdgeInsets.fromLTRB(
            20, top + (compact ? 6 : 28), 20, compact ? 8 : 22),
        child: compact
            ? SizedBox(
                height: 28,
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  alignment: Alignment.centerLeft,
                  child: Row(
                    children: [
                      Text('Thunder Xe1', style: product),
                      const SizedBox(width: 12),
                      Container(width: 1, height: 16, color: Colors.white54),
                      const SizedBox(width: 12),
                      Text(
                        'Terms and conditions',
                        style: theme.titleMedium?.copyWith(
                          color: Colors.white,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                ),
              )
            : Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Thunder Xe1', style: product),
                  const SizedBox(height: 8),
                  Semantics(
                    header: true,
                    child: Text('Terms and conditions', style: title),
                  ),
                  const SizedBox(height: 14),
                  Container(
                    width: 48,
                    height: 3,
                    color: Colors.white,
                  ),
                ],
              ),
      ),
    );
  }
}

class _TermsSections extends StatelessWidget {
  const _TermsSections({required this.compact});

  final bool compact;

  @override
  Widget build(BuildContext context) {
    final tiles = [
      for (var i = 0; i < termsPoints.length; i++)
        _TermsSection(
          point: termsPoints[i],
          compact: compact,
          showDivider: !compact && i < termsPoints.length - 1,
        ),
    ];
    if (!compact) {
      return Column(children: tiles);
    }
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Expanded(child: Column(children: tiles.sublist(0, 2))),
        const SizedBox(width: 20),
        Expanded(child: Column(children: tiles.sublist(2))),
      ],
    );
  }
}

class _TermsSection extends StatelessWidget {
  const _TermsSection({
    required this.point,
    required this.compact,
    required this.showDivider,
  });

  final TermsPoint point;
  final bool compact;
  final bool showDivider;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context).textTheme;
    return Semantics(
      container: true,
      excludeSemantics: true,
      label: '${point.title}. ${point.body}',
      child: Padding(
        padding: EdgeInsets.only(bottom: compact ? 2 : 4),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Container(width: 3, color: ThunderColors.ferrariRed),
                  SizedBox(width: compact ? 10 : 14),
                  Expanded(
                    child: Padding(
                      padding: EdgeInsets.symmetric(vertical: compact ? 2 : 8),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            point.title,
                            style:
                                (compact ? theme.titleSmall : theme.titleMedium)
                                    ?.copyWith(
                              fontWeight: FontWeight.w700,
                              color: ThunderColors.burgundy,
                              height: 1.15,
                            ),
                          ),
                          SizedBox(height: compact ? 1 : 6),
                          Text(
                            point.body,
                            style:
                                (compact ? theme.bodyMedium : theme.bodyLarge)
                                    ?.copyWith(
                              color: ThunderColors.ink,
                              height: compact ? 1.2 : 1.35,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            ),
            if (showDivider)
              const Padding(
                padding: EdgeInsets.only(left: 17, top: 12, bottom: 8),
                child: Divider(height: 1, color: ThunderColors.border),
              ),
          ],
        ),
      ),
    );
  }
}

class _AcceptPanel extends StatelessWidget {
  const _AcceptPanel({
    required this.accepted,
    required this.saving,
    required this.compact,
    required this.onChanged,
    required this.onAccept,
  });

  final bool accepted;
  final bool saving;
  final bool compact;
  final ValueChanged<bool> onChanged;
  final VoidCallback onAccept;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context).textTheme;
    final help = Text(
      termsConsentHelp,
      style: theme.bodyMedium?.copyWith(
        color: ThunderColors.textMuted,
        height: 1.35,
      ),
    );
    final box = CheckboxListTile(
      dense: true,
      contentPadding: EdgeInsets.zero,
      visualDensity: compact ? VisualDensity.compact : VisualDensity.standard,
      value: accepted,
      onChanged: saving ? null : (value) => onChanged(value ?? false),
      title: const Text('I accept these terms'),
      controlAffinity: ListTileControlAffinity.leading,
    );
    final button = FilledButton(
      style: FilledButton.styleFrom(
        minimumSize: Size(compact ? 132 : double.infinity, 48),
        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
      ),
      onPressed: accepted && !saving ? onAccept : null,
      child: Text(saving ? 'SAVING…' : 'ACCEPT'),
    );
    return DecoratedBox(
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: ThunderColors.border),
      ),
      child: Padding(
        padding:
            EdgeInsets.fromLTRB(12, compact ? 4 : 16, 12, compact ? 4 : 16),
        child: compact
            ? Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  help,
                  Row(
                    children: [
                      Expanded(child: box),
                      const SizedBox(width: 8),
                      button,
                    ],
                  ),
                ],
              )
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  help,
                  const SizedBox(height: 4),
                  box,
                  const SizedBox(height: 8),
                  button,
                ],
              ),
      ),
    );
  }
}
