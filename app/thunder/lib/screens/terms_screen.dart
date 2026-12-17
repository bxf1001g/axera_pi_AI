import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../providers/setup_provider.dart';
import '../services/google_auth.dart';
import '../theme/thunder_theme.dart';

/// The only confirmed clause. A second clause is not written yet.
const String confirmedTermsClause =
    'On fog or heavy rain the gun can stop working because the camera cannot see.';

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
    context.go(homeForSetup(setup));
  }

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.viewPaddingOf(context).bottom;
    return Scaffold(
      appBar: AppBar(title: const Text('Terms and conditions')),
      body: ListView(
        padding: EdgeInsets.fromLTRB(20, 20, 20, 12 + bottom),
        children: [
          const Text(confirmedTermsClause),
          // Second clause: the wording is not finished.
          // Add that sentence here when it is confirmed.
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            value: _accepted,
            onChanged: _saving
                ? null
                : (value) => setState(() => _accepted = value ?? false),
            title: const Text('I accept'),
            controlAffinity: ListTileControlAffinity.leading,
          ),
          FilledButton(
            onPressed: _accepted && !_saving ? _continue : null,
            child: Text(_saving ? 'SAVING…' : 'CONTINUE'),
          ),
        ],
      ),
    );
  }
}
