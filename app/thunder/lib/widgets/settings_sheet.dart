import 'package:flutter/material.dart';

import '../theme/thunder_theme.dart';

/// Settings actions. The sheet is as tall as its rows, stays above the
/// system navigation inset, and scrolls when the rows no longer fit.
class SettingsSheet extends StatelessWidget {
  const SettingsSheet({
    super.key,
    required this.onMyDevices,
    required this.onSubscription,
    required this.onDeviceCode,
    required this.onSignOut,
    this.onDeleteAccount,
    this.accountEmail,
  });

  final VoidCallback onMyDevices;
  final VoidCallback onSubscription;
  final VoidCallback onDeviceCode;
  final VoidCallback onSignOut;
  final VoidCallback? onDeleteAccount;
  final String? accountEmail;

  static const sheetKey = Key('settings-sheet');

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.viewPaddingOf(context).bottom;
    return Padding(
      key: sheetKey,
      padding: EdgeInsets.only(bottom: bottom),
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(12, 16, 12, 12),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Semantics(
              header: true,
              child: Text('SETTINGS', style: labelCaps(context)),
            ),
            const SizedBox(height: 8),
            ListTile(
              leading: const Icon(Icons.devices_other),
              title: const Text('My devices'),
              subtitle: const Text('Switch boxes or add another'),
              onTap: onMyDevices,
            ),
            ListTile(
              leading: const Icon(Icons.payments_outlined),
              title: const Text('Subscription'),
              subtitle: const Text('Rent status and Razorpay pay'),
              onTap: onSubscription,
            ),
            ListTile(
              leading: const Icon(Icons.wifi_protected_setup),
              title: const Text('Device code'),
              subtitle: const Text(
                'Enter again after a restart if firing fails',
              ),
              onTap: onDeviceCode,
            ),
            ListTile(
              leading: const Icon(Icons.logout),
              title: const Text('Sign out'),
              subtitle: Text(accountEmail ?? 'Leave this Google sign-in'),
              onTap: onSignOut,
            ),
            if (onDeleteAccount != null)
              ListTile(
                leading: const Icon(Icons.delete_forever_outlined),
                title: const Text('Delete account'),
                subtitle: const Text(
                  'Removes this Google login from Thunder',
                ),
                onTap: onDeleteAccount,
              ),
          ],
        ),
      ),
    );
  }
}
