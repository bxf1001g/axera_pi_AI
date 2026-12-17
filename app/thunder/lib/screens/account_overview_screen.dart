import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../providers/setup_provider.dart';
import '../services/account_catalog.dart';
import '../services/account_session.dart';
import '../theme/thunder_theme.dart';

/// Read-only list of boxes saved on the signed-in account.
///
/// Shown after a reinstall, when this phone has no device code. Nothing here
/// connects, pairs, or unlocks controls.
class AccountOverviewScreen extends ConsumerStatefulWidget {
  const AccountOverviewScreen({super.key});

  @override
  ConsumerState<AccountOverviewScreen> createState() =>
      _AccountOverviewScreenState();
}

class _AccountOverviewScreenState extends ConsumerState<AccountOverviewScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final setup = ref.read(setupProvider);
      if (setup.accountLookup == AccountLookup.idle) {
        ref.read(setupProvider.notifier).loadAccountOverview();
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final setup = ref.watch(setupProvider);
    final bottom = MediaQuery.viewPaddingOf(context).bottom;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Your account'),
        automaticallyImplyLeading: false,
      ),
      body: switch (setup.accountLookup) {
        AccountLookup.loading => const _AccountLoading(),
        AccountLookup.idle => const _AccountMessage(
            message: 'Sign in to see the boxes saved on this account.',
          ),
        AccountLookup.error => _AccountError(
            message: setup.accountError ??
                'Could not load the boxes on this account.',
            onRetry: () =>
                ref.read(setupProvider.notifier).loadAccountOverview(),
          ),
        AccountLookup.empty => _AccountEmpty(
            onSetup: () => context.go('/wifi'),
          ),
        AccountLookup.ready => _AccountDevices(
            devices: setup.accountDevices,
            selectedId: setup.selectedAccountDeviceId,
            onSelect: (id) =>
                ref.read(setupProvider.notifier).selectAccountDevice(id),
            onSignOut: () async {
              await signOutAccount(ref);
              if (!context.mounted) return;
              context.go('/login');
            },
            bottom: bottom,
          ),
      },
    );
  }
}

class _AccountMessage extends StatelessWidget {
  const _AccountMessage({required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(24),
      child: Center(
        child: Text(
          message,
          textAlign: TextAlign.center,
          style: Theme.of(context).textTheme.bodyLarge,
        ),
      ),
    );
  }
}

class _AccountLoading extends StatelessWidget {
  const _AccountLoading();

  @override
  Widget build(BuildContext context) {
    return const Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          CircularProgressIndicator(),
          SizedBox(height: 16),
          Text('Loading your account'),
        ],
      ),
    );
  }
}

class _AccountError extends StatelessWidget {
  const _AccountError({required this.message, required this.onRetry});

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Icon(Icons.cloud_off, size: 40, color: ThunderColors.textMuted),
          const SizedBox(height: 12),
          Text(
            message,
            textAlign: TextAlign.center,
            style: Theme.of(context).textTheme.bodyLarge,
          ),
          const SizedBox(height: 16),
          FilledButton(
            onPressed: onRetry,
            child: const Text('TRY AGAIN'),
          ),
        ],
      ),
    );
  }
}

class _AccountEmpty extends StatelessWidget {
  const _AccountEmpty({required this.onSetup});

  final VoidCallback onSetup;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Text(
            'No Thunder boxes are saved on this Google account.',
            textAlign: TextAlign.center,
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 12),
          Text(
            'A box set up on another phone stays on that account. This phone does not gain its device code.',
            textAlign: TextAlign.center,
            style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                  color: ThunderColors.textMuted,
                  height: 1.35,
                ),
          ),
          const SizedBox(height: 20),
          FilledButton(
            onPressed: onSetup,
            child: const Text('SET UP A BOX'),
          ),
        ],
      ),
    );
  }
}

class _AccountDevices extends StatelessWidget {
  const _AccountDevices({
    required this.devices,
    required this.selectedId,
    required this.onSelect,
    required this.onSignOut,
    required this.bottom,
  });

  final List<OwnedDevice> devices;
  final String? selectedId;
  final ValueChanged<String> onSelect;
  final VoidCallback onSignOut;
  final double bottom;

  @override
  Widget build(BuildContext context) {
    OwnedDevice? selected;
    for (final device in devices) {
      if (device.deviceId == selectedId) selected = device;
    }
    selected ??= devices.first;
    final others = [
      for (final device in devices)
        if (device.deviceId != selected.deviceId) device,
    ];
    final title = selected.operatorName.isEmpty
        ? 'Your Thunder box'
        : selected.operatorName;
    return ListView(
      padding: EdgeInsets.fromLTRB(20, 16, 20, 16 + bottom),
      children: [
        Text(
          title,
          key: const Key('account-dashboard-title'),
          style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                fontWeight: FontWeight.w700,
                color: ThunderColors.ink,
              ),
        ),
        const SizedBox(height: 4),
        Text(
          selected.deviceId,
          style: Theme.of(context).textTheme.titleMedium?.copyWith(
                color: ThunderColors.ferrariRed,
                fontWeight: FontWeight.w600,
              ),
        ),
        const SizedBox(height: 6),
        Text(
          devices.length == 1
              ? '1 box saved on this Google account.'
              : '${devices.length} boxes saved on this Google account.',
          style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                color: ThunderColors.textMuted,
              ),
        ),
        const SizedBox(height: 14),
        const Card(
          color: Color(0xFFFFF6F4),
          child: Padding(
            padding: EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'Read only',
                  style: TextStyle(
                    fontWeight: FontWeight.w700,
                    color: ThunderColors.ink,
                  ),
                ),
                SizedBox(height: 6),
                Text(
                  'Controls are off on this phone. This phone does not have the device code.',
                  style: TextStyle(height: 1.35, color: ThunderColors.ink),
                ),
              ],
            ),
          ),
        ),
        if (others.isNotEmpty) ...[
          const SizedBox(height: 18),
          Text(
            'Other boxes on this account',
            style: Theme.of(context).textTheme.titleSmall,
          ),
          const SizedBox(height: 4),
          for (final device in others)
            ListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(device.deviceId),
              subtitle: Text(
                device.operatorName.isEmpty
                    ? 'No operator name saved'
                    : device.operatorName,
              ),
              onTap: () => onSelect(device.deviceId),
            ),
        ],
        const SizedBox(height: 8),
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton(
            onPressed: onSignOut,
            child: const Text('Sign out'),
          ),
        ),
      ],
    );
  }
}
