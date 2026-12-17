import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../providers/setup_provider.dart';
import '../theme/thunder_theme.dart';
import '../widgets/thunder_widgets.dart';

class AddGunsScreen extends ConsumerWidget {
  const AddGunsScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final setup = ref.watch(setupProvider);
    final guns = setup.guns;
    return Scaffold(
      appBar: const ThunderAppBar(subtitle: 'STEP 5 · GUNS'),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Expanded(
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(20, 20, 20, 8),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const StepProgress(current: 5, total: 7),
                  const SizedBox(height: 16),
                  Text('REPELLER GUNS', style: labelCaps(context)),
                  const SizedBox(height: 8),
                  Text(
                    'Switch on a gun, then tap Discover — no QR needed.',
                    style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                          fontSize: 13,
                          color: ThunderColors.textMuted,
                        ),
                  ),
                  const SizedBox(height: 16),
                  if (guns.isEmpty)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 32),
                      child: Column(
                        children: [
                          Icon(Icons.sensors_off,
                              size: 48,
                              color: ThunderColors.textMuted
                                  .withValues(alpha: 0.5)),
                          const SizedBox(height: 12),
                          Text('No guns added yet', style: labelCaps(context)),
                        ],
                      ),
                    )
                  else
                    ...guns.map(
                      (g) => GunListTile(
                        gun: g,
                        selected: false,
                        onTap: () {},
                        onRemove: () =>
                            ref.read(setupProvider.notifier).removeGun(g.id),
                      ),
                    ),
                ],
              ),
            ),
          ),
          ThunderBottomPanel(
            children: [
                  OutlinedButton.icon(
                    onPressed: guns.length >= 8
                        ? null
                        : () => context.push('/discover-guns'),
                    icon: const Icon(Icons.sensors),
                    label: const Text('DISCOVER NEARBY'),
                  ),
                  const SizedBox(height: 8),
                  OutlinedButton.icon(
                    onPressed: guns.length >= 8
                        ? null
                        : () => addGunManually(context, ref),
                    icon: const Icon(Icons.edit),
                    label: const Text('ENTER GUN ID'),
                  ),
                  const SizedBox(height: 8),
                  OutlinedButton.icon(
                    onPressed: guns.length >= 8
                        ? null
                        : () => context.push('/scan-gun'),
                    icon: const Icon(Icons.qr_code_scanner),
                    label: const Text('SCAN GUN QR'),
                  ),
                  const SizedBox(height: 8),
                  FilledButton(
                    onPressed: guns.isEmpty
                        ? null
                        : () {
                            ref.read(setupProvider.notifier).selectGunIndex(0);
                            context.push('/config');
                          },
                    child: const Text('SET UP GUNS'),
                  ),
                ],
          ),
        ],
      ),
    );
  }
}

Future<void> addGunManually(BuildContext context, WidgetRef ref) async {
  final result = await showDialog<({String id, int slot})>(
    context: context,
    useSafeArea: true,
    builder: (_) => const AddGunDialog(),
  );
  if (result == null || !context.mounted) return;
  final id = result.id.trim().toUpperCase();
  final slot = result.slot;
  if (!id.startsWith('GN-') || id.length < 6) {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Enter a gun ID such as GN-7E9C5BA7')),
    );
    return;
  }
  final added = await ref.read(setupProvider.notifier).addGunFromDiscovery(
        id,
        slot: slot,
        manual: true,
      );
  if (!context.mounted) return;
  if (added) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text('$id added on slot $slot')),
    );
    return;
  }
  final err = ref.read(setupProvider).error;
  ScaffoldMessenger.of(context).showSnackBar(
    SnackBar(content: Text(err ?? 'Could not add the gun')),
  );
}

/// Full-screen so the Gun ID field stays on screen in landscape and when
/// the keyboard is open. A short alert left only Cancel and Add visible.
class AddGunDialog extends StatefulWidget {
  const AddGunDialog({super.key});

  @override
  State<AddGunDialog> createState() => _AddGunDialogState();
}

class _AddGunDialogState extends State<AddGunDialog> {
  final _id = TextEditingController();
  var _slot = 0;

  @override
  void dispose() {
    _id.dispose();
    super.dispose();
  }

  void _close(({String id, int slot})? result) {
    FocusManager.instance.primaryFocus?.unfocus();
    Navigator.pop(context, result);
  }

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.viewPaddingOf(context).bottom;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Add gun'),
        automaticallyImplyLeading: false,
      ),
      body: ListView(
        padding: EdgeInsets.fromLTRB(20, 16, 20, 12 + bottom),
        children: [
          TextField(
            controller: _id,
            autofocus: true,
            textCapitalization: TextCapitalization.characters,
            decoration: const InputDecoration(
              labelText: 'Gun ID',
              hintText: 'GN-7E9C5BA7',
            ),
          ),
          const SizedBox(height: 12),
          const Text(
            'Enter the gun ID printed by the gun. Slot 0 matches a gun flashed as slot 0.',
          ),
          const SizedBox(height: 12),
          const Text('Slot'),
          // DropdownButtonFormField inside a route trips
          // '_dependents.isEmpty' when the route closes.
          DropdownButton<int>(
            value: _slot,
            isExpanded: true,
            items: [
              for (var i = 0; i < 8; i++)
                DropdownMenuItem(value: i, child: Text('Slot $i')),
            ],
            onChanged: (value) {
              if (value == null) return;
              setState(() => _slot = value);
            },
          ),
          const SizedBox(height: 8),
          OverflowBar(
            alignment: MainAxisAlignment.end,
            spacing: 8,
            overflowAlignment: OverflowBarAlignment.end,
            children: [
              TextButton(
                onPressed: () => _close(null),
                child: const Text('CANCEL'),
              ),
              FilledButton(
                onPressed: () => _close((id: _id.text, slot: _slot)),
                child: const Text('ADD'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
