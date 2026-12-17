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
  'On fog or heavy rain the camera may not see birds, so the gun can stop.',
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
    if (GoogleAuth.ready && GoogleAuth.currentUser == null) {
      context.go('/login');
      return;
    }
    if (GoogleAuth.ready &&
        GoogleAuth.currentUser != null &&
        !setup.setupComplete) {
      await ref.read(setupProvider.notifier).loadAccountOverview();
      if (!mounted) return;
    }
    context.go(homeForSetup(ref.read(setupProvider)));
  }

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.viewPaddingOf(context).bottom;
    final titleStyle = Theme.of(context).textTheme.headlineSmall?.copyWith(
          fontWeight: FontWeight.w700,
          color: ThunderColors.ink,
          height: 1.2,
        );
    return PopScope(
      canPop: false,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Terms'),
          automaticallyImplyLeading: false,
        ),
        body: LayoutBuilder(
          builder: (context, constraints) {
            final acceptMax = constraints.maxHeight * 0.46;
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Expanded(
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(20, 20, 20, 12),
                    children: [
                      Semantics(
                        header: true,
                        child: Text('Terms and conditions', style: titleStyle),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        'Thunder Xe1',
                        style: Theme.of(context).textTheme.titleMedium?.copyWith(
                              color: ThunderColors.ferrariRed,
                              fontWeight: FontWeight.w600,
                            ),
                      ),
                      const SizedBox(height: 18),
                      Text(
                        'Agreement',
                        style: Theme.of(context).textTheme.titleMedium?.copyWith(
                              fontWeight: FontWeight.w700,
                            ),
                      ),
                      const SizedBox(height: 8),
                      for (var i = 0; i < termsClauses.length; i++) ...[
                        _TermsClause(
                          number: i + 1,
                          total: termsClauses.length,
                          text: termsClauses[i],
                        ),
                        const SizedBox(height: 10),
                      ],
                    ],
                  ),
                ),
                ConstrainedBox(
                  constraints: BoxConstraints(maxHeight: acceptMax),
                  child: Material(
                    color: Colors.white,
                    elevation: 8,
                    child: SingleChildScrollView(
                      padding: EdgeInsets.fromLTRB(8, 8, 12, 12 + bottom),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            'Consent',
                            style: Theme.of(context).textTheme.titleMedium?.copyWith(
                                  fontWeight: FontWeight.w700,
                                ),
                          ),
                          CheckboxListTile(
                            contentPadding:
                                const EdgeInsets.symmetric(horizontal: 4),
                            value: _accepted,
                            onChanged: _saving
                                ? null
                                : (value) =>
                                    setState(() => _accepted = value ?? false),
                            title: const Text('I accept these terms'),
                            controlAffinity: ListTileControlAffinity.leading,
                          ),
                          FilledButton(
                            onPressed: _accepted && !_saving ? _continue : null,
                            child: Text(_saving ? 'SAVING…' : 'ACCEPT'),
                          ),
                        ],
                      ),
                    ),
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

class _TermsClause extends StatelessWidget {
  const _TermsClause({
    required this.number,
    required this.total,
    required this.text,
  });

  final int number;
  final int total;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      container: true,
      excludeSemantics: true,
      label: 'Point $number of $total. $text',
      child: Card(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 14, 16, 14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              ExcludeSemantics(
                child: Container(
                  width: 32,
                  height: 32,
                  alignment: Alignment.center,
                  decoration: const BoxDecoration(
                    color: ThunderColors.burgundy,
                    shape: BoxShape.circle,
                  ),
                  child: Text(
                    '$number',
                    style: const TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w700,
                      fontSize: 14,
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  text,
                  style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                        height: 1.4,
                        color: ThunderColors.ink,
                      ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
