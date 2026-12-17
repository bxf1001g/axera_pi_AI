import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../providers/setup_provider.dart';
import '../services/google_auth.dart';
import '../theme/thunder_theme.dart';

/// Farmer-facing terms. These sentences are the whole agreement.
const List<String> termsClauses = [
  'Sold for farm use with Thunder Xe1.',
  'One-year warranty.',
  'The system can reduce bird activity. It does not guarantee 100% bird clearance or crop protection.',
  'In fog or heavy rain, the camera may not see birds, so the gun can stop.',
  'You must accept these terms before you can continue into the app.',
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
    final bottom = MediaQuery.viewPaddingOf(context).bottom;
    final body = Theme.of(context).textTheme.bodyLarge?.copyWith(
          height: 1.3,
          color: ThunderColors.ink,
        );
    return PopScope(
      canPop: false,
      child: Scaffold(
        appBar: AppBar(
          toolbarHeight: 48,
          title: const Text('Terms and conditions'),
          automaticallyImplyLeading: false,
        ),
        body: LayoutBuilder(
          builder: (context, constraints) {
            final compact = constraints.maxHeight < 520;
            final scaled = MediaQuery.textScalerOf(context).scale(1) > 1.3;
            final accept = _AcceptBar(
              accepted: _accepted,
              saving: _saving,
              compact: compact,
              bottom: bottom,
              onChanged: (value) => setState(() => _accepted = value),
              onAccept: _continue,
            );
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Expanded(
                  child: ListView(
                    padding: EdgeInsets.fromLTRB(20, compact ? 8 : 16, 20, 8),
                    children: [
                      Text(
                        'Thunder Xe1',
                        style: Theme.of(context).textTheme.titleSmall?.copyWith(
                              color: ThunderColors.ferrariRed,
                              fontWeight: FontWeight.w600,
                            ),
                      ),
                      SizedBox(height: compact ? 6 : 12),
                      for (var i = 0; i < termsClauses.length; i++)
                        _TermsClause(
                          number: i + 1,
                          total: termsClauses.length,
                          text: termsClauses[i],
                          style: body,
                          compact: compact,
                        ),
                    ],
                  ),
                ),
                if (scaled)
                  ConstrainedBox(
                    constraints: BoxConstraints(
                      maxHeight: constraints.maxHeight * 0.36,
                    ),
                    child: SingleChildScrollView(child: accept),
                  )
                else
                  accept,
              ],
            );
          },
        ),
      ),
    );
  }
}

class _AcceptBar extends StatelessWidget {
  const _AcceptBar({
    required this.accepted,
    required this.saving,
    required this.compact,
    required this.bottom,
    required this.onChanged,
    required this.onAccept,
  });

  final bool accepted;
  final bool saving;
  final bool compact;
  final double bottom;
  final ValueChanged<bool> onChanged;
  final VoidCallback onAccept;

  @override
  Widget build(BuildContext context) {
    final box = CheckboxListTile(
      dense: true,
      visualDensity: VisualDensity.compact,
      contentPadding: const EdgeInsets.symmetric(horizontal: 4),
      value: accepted,
      onChanged: saving ? null : (value) => onChanged(value ?? false),
      title: const Text('I accept these terms'),
      controlAffinity: ListTileControlAffinity.leading,
    );
    final button = FilledButton(
      style: FilledButton.styleFrom(
        minimumSize: const Size(120, 44),
        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
      ),
      onPressed: accepted && !saving ? onAccept : null,
      child: Text(saving ? 'SAVING…' : 'ACCEPT'),
    );
    return Material(
      color: Colors.white,
      child: Padding(
        padding: EdgeInsets.fromLTRB(8, compact ? 2 : 6, 12, 8 + bottom),
        child: compact
            ? Row(
                children: [
                  Expanded(child: box),
                  const SizedBox(width: 8),
                  button,
                ],
              )
            : Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  box,
                  const SizedBox(height: 4),
                  button,
                ],
              ),
      ),
    );
  }
}

class _TermsClause extends StatelessWidget {
  const _TermsClause({
    required this.number,
    required this.total,
    required this.text,
    required this.style,
    required this.compact,
  });

  final int number;
  final int total;
  final String text;
  final TextStyle? style;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      container: true,
      excludeSemantics: true,
      label: 'Point $number of $total. $text',
      child: Padding(
        padding: EdgeInsets.only(bottom: compact ? 6 : 10),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
              width: 22,
              child: Text(
                '$number',
                style: style?.copyWith(
                  color: ThunderColors.ferrariRed,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            Expanded(child: Text(text, style: style)),
          ],
        ),
      ),
    );
  }
}
