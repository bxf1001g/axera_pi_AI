import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:razorpay_flutter/razorpay_flutter.dart';

import '../providers/connection_provider.dart';
import '../providers/dashboard_provider.dart';
import '../providers/setup_provider.dart';
import '../services/billing_api.dart';
import '../services/google_auth.dart';
import '../theme/thunder_theme.dart';

/// Production billing host (AWS).
const String kBillingBaseUrl = 'https://billing.axonyxquantum.com';

const Map<int, int> kPackagePrices = {
  1: 9500,
  3: 27000,
  6: 49800,
};

/// Customer recharge packages (2‑mo is handover advance only — never shown).
const List<int> kCustomerPackages = [1, 3, 6];

/// Rent status + fixed packages + Razorpay Checkout.
class SubscriptionScreen extends ConsumerStatefulWidget {
  const SubscriptionScreen({super.key});

  @override
  ConsumerState<SubscriptionScreen> createState() => _SubscriptionScreenState();
}

class _SubscriptionScreenState extends ConsumerState<SubscriptionScreen> {
  late final Razorpay _razorpay;
  Map<String, dynamic>? _lease;
  Map<String, dynamic>? _quote;
  String? _error;
  String? _pendingOrderId;
  bool _loading = true;
  bool _paying = false;
  int _months = 1;
  Timer? _tick;
  Duration _remaining = Duration.zero;

  @override
  void initState() {
    super.initState();
    _razorpay = Razorpay();
    _razorpay.on(Razorpay.EVENT_PAYMENT_SUCCESS, _onSuccess);
    _razorpay.on(Razorpay.EVENT_PAYMENT_ERROR, _onError);
    _razorpay.on(Razorpay.EVENT_EXTERNAL_WALLET, _onWallet);
    WidgetsBinding.instance.addPostFrameCallback((_) => _reload());
  }

  @override
  void dispose() {
    _tick?.cancel();
    _razorpay.clear();
    super.dispose();
  }

  BillingApi get _api => BillingApi(baseUrl: kBillingBaseUrl);

  Future<BillingApi> _authedApi() async {
    final user = GoogleAuth.currentUser;
    if (user == null) {
      throw BillingException('Sign in to manage this subscription.');
    }
    final token = await user.getIdToken();
    if (token == null || token.isEmpty) {
      throw BillingException('Sign in to manage this subscription.');
    }
    return BillingApi(
      baseUrl: kBillingBaseUrl,
      idToken: token,
      pairingCode: ref.read(setupProvider).secret,
    );
  }

  String get _deviceUid {
    final direct = ref.read(connectionProvider).deviceUid.trim();
    if (direct.isNotEmpty) return direct;
    final vid = _visionId;
    if (vid.isEmpty) return '';
    for (final d in ref.read(setupProvider).roster) {
      if (d.visionId.toUpperCase() == vid && d.deviceUid.trim().isNotEmpty) {
        return d.deviceUid.trim();
      }
    }
    return '';
  }

  String get _visionId =>
      (ref.read(setupProvider).visionNode?.id ?? '').trim().toUpperCase();

  String get _customerUid {
    final uid = GoogleAuth.currentUser?.uid ?? '';
    return uid;
  }

  int get _lastPackageMonths {
    final fromLease = int.tryParse('${_lease?['last_package_months'] ?? ''}');
    if (fromLease != null && fromLease > 0) return fromLease;
    final pays = _lease?['payments'];
    if (pays is List && pays.isNotEmpty) {
      final last = pays.last;
      if (last is Map) {
        return int.tryParse('${last['months'] ?? ''}') ?? 0;
      }
    }
    return 0;
  }

  bool get _active => (_lease?['status']?.toString() ?? '') == 'active';

  bool get _isPurchase {
    final mode = (_lease?['commercial_mode']?.toString() ?? 'rental')
        .toLowerCase()
        .trim();
    return mode == 'purchase' || mode == 'owned';
  }

  List<Map<String, dynamic>> get _packageRows {
    final pkgs = _quote?['packages'];
    if (pkgs is List && pkgs.isNotEmpty) {
      final out = <Map<String, dynamic>>[];
      for (final p in pkgs) {
        if (p is! Map) continue;
        final m = int.tryParse('${p['months'] ?? ''}');
        if (m == null || m == 2) continue; // never show 2‑mo recharge
        out.add({
          'months': m,
          'amount_inr': int.tryParse('${p['amount_inr']}') ??
              kPackagePrices[m] ??
              0,
          'enabled': p['enabled'] != false,
          'reason': '${p['reason'] ?? ''}',
        });
      }
      if (out.isNotEmpty) return out;
    }
    final daysLeft = _remaining.inDays;
    return [
      for (final m in kCustomerPackages)
        {
          'months': m,
          'amount_inr': kPackagePrices[m] ?? 0,
          'enabled': !_active || m != 1 || daysLeft <= 14,
          'reason': (_active && m == 1 && daysLeft > 14)
              ? 'unlocks_near_expiry'
              : '',
        },
    ];
  }

  int _priceFor(int months) {
    for (final p in _packageRows) {
      if (p['months'] == months) {
        return p['amount_inr'] as int? ?? kPackagePrices[months] ?? 0;
      }
    }
    return kPackagePrices[months] ?? 0;
  }

  bool _isEnabled(int months) {
    for (final p in _packageRows) {
      if (p['months'] == months) return p['enabled'] == true;
    }
    return false;
  }

  void _startCountdown(String? paidUntilIso) {
    _tick?.cancel();
    final until = DateTime.tryParse(paidUntilIso ?? '');
    if (until == null) {
      _remaining = Duration.zero;
      return;
    }
    void beat() {
      final left = until.toUtc().difference(DateTime.now().toUtc());
      if (!mounted) return;
      setState(() => _remaining = left.isNegative ? Duration.zero : left);
    }

    beat();
    _tick = Timer.periodic(const Duration(seconds: 1), (_) => beat());
  }

  String _fmtCountdown(Duration d) {
    if (d.inSeconds <= 0) return 'Expired';
    final days = d.inDays;
    final hours = d.inHours % 24;
    final mins = d.inMinutes % 60;
    final secs = d.inSeconds % 60;
    if (days > 0) {
      return '${days}d ${hours.toString().padLeft(2, '0')}h '
          '${mins.toString().padLeft(2, '0')}m';
    }
    return '${hours.toString().padLeft(2, '0')}:'
        '${mins.toString().padLeft(2, '0')}:'
        '${secs.toString().padLeft(2, '0')}';
  }

  String _prettyUntil(String? iso) {
    if (iso == null || iso.isEmpty) return '—';
    final dt = DateTime.tryParse(iso);
    if (dt == null) return iso;
    final local = dt.toLocal();
    final y = local.year.toString().padLeft(4, '0');
    final m = local.month.toString().padLeft(2, '0');
    final d = local.day.toString().padLeft(2, '0');
    return '$y-$m-$d';
  }

  String _packageLabel(int months) {
    switch (months) {
      case 1:
        return 'Monthly';
      case 2:
        return '2 months';
      case 3:
        return '3 months';
      case 6:
        return '6 months';
      default:
        return '$months mo';
    }
  }

  Future<void> _reload() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      if (_deviceUid.isEmpty) {
        throw BillingException(
          'No cloud device id on this phone. Pair the box again.',
        );
      }
      final api = await _authedApi();
      final lease = await api.fetchLease(_deviceUid);
      var months = _months;
      final quoteProbe = await api.quote(
        customerUid: _customerUid,
        months: months == 2 ? 3 : months,
        deviceUid: _deviceUid,
      );
      final allowed = <int>[];
      final pkgs = quoteProbe['packages'];
      if (pkgs is List) {
        for (final p in pkgs) {
          if (p is! Map) continue;
          final m = int.tryParse('${p['months'] ?? ''}');
          if (m == null || m == 2) continue;
          final enabled = p['enabled'] != false;
          if (enabled) allowed.add(m);
        }
      }
      if (allowed.isEmpty) {
        allowed.addAll(const [3, 6]);
      }
      if (!allowed.contains(months)) {
        months = allowed.first;
      }
      final quote = months == _months
          ? quoteProbe
          : await api.quote(
              customerUid: _customerUid,
              months: months,
              deviceUid: _deviceUid,
            );
      if (!mounted) return;
      setState(() {
        _lease = lease;
        _quote = quote;
        _months = months;
        _loading = false;
      });
      _startCountdown(lease?['paid_until']?.toString());
      // Auto-heal: if cloud says active/owned while Cubie still reports expired,
      // re-push over MQTT in the background so the unit unlocks automatically.
      final cloudStatus = (lease?['status']?.toString() ?? '').toLowerCase();
      final cloudMode =
          (lease?['commercial_mode']?.toString() ?? 'rental').toLowerCase();
      final cloudActive = cloudStatus == 'active' ||
          cloudStatus == 'grace' ||
          cloudMode == 'purchase' ||
          cloudMode == 'owned';
      if (cloudActive && ref.read(dashboardProvider).leaseExpired) {
        unawaited(() async {
          try {
            await api.pushLease(deviceUid: _deviceUid);
            await ref.read(dashboardProvider.notifier).refresh();
          } catch (_) {}
        }());
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = e.toString();
      });
    }
  }

  Future<void> _pay() async {
    if (_paying) return;
    setState(() {
      _paying = true;
      _error = null;
    });
    try {
      if (_visionId.isEmpty || _deviceUid.isEmpty) {
        throw BillingException('Device id missing — open the box from My devices.');
      }
      final api = await _authedApi();
      final order = await api.createOrder(
        deviceUid: _deviceUid,
        visionId: _visionId,
        customerUid: _customerUid,
        months: _months,
      );
      final key = order['key_id']?.toString() ?? '';
      final orderId = order['order_id']?.toString() ?? '';
      final amountRaw = order['amount_paise'];
      final amount = amountRaw is int
          ? amountRaw
          : int.tryParse('$amountRaw') ?? 0;
      if (key.isEmpty || orderId.isEmpty || amount < 100) {
        throw BillingException('Billing server did not return a valid order.');
      }
      _pendingOrderId = orderId;
      Future<void>.delayed(const Duration(seconds: 90), () {
        if (mounted && _paying) setState(() => _paying = false);
      });
      _razorpay.open({
        'key': key,
        'amount': amount,
        'currency': 'INR',
        'name': 'Axonyx Thunder',
        'description': '${_packageLabel(_months)} · $_visionId',
        'order_id': orderId,
        'retry': {'enabled': true, 'max_count': 1},
        'prefill': {
          if ((GoogleAuth.currentUser?.email ?? '').isNotEmpty)
            'email': GoogleAuth.currentUser?.email,
        },
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _paying = false;
        _error = e.toString();
      });
    }
  }

  Future<void> _applyLeaseResult(
    Map<String, dynamic> confirmed, {
    required String okLabel,
  }) async {
    if (!mounted) return;
    final lease = confirmed['lease'];
    final until = lease is Map ? lease['paid_until']?.toString() : null;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          until == null
              ? okLabel
              : '$okLabel ${_packageLabel(_months)} active until ${_prettyUntil(until)}',
        ),
        duration: const Duration(seconds: 5),
      ),
    );
    _pendingOrderId = null;
    await _reload();
  }

  Future<void> _syncPendingOrder({String? hint}) async {
    final orderId = _pendingOrderId;
    if (orderId == null || orderId.isEmpty) {
      if (!mounted) return;
      setState(() {
        _error = hint ?? 'No pending order to sync.';
        _paying = false;
      });
      return;
    }
    setState(() {
      _paying = true;
      _error = null;
    });
    try {
      final api = await _authedApi();
      final synced = await api.syncOrder(orderId: orderId);
      await _applyLeaseResult(synced, okLabel: 'Payment synced.');
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = '${hint ?? 'Checkout error.'} Sync: $e';
        _paying = false;
      });
    } finally {
      if (mounted && _paying) setState(() => _paying = false);
    }
  }

  Future<void> _onSuccess(PaymentSuccessResponse response) async {
    setState(() {
      _paying = true;
      _error = null;
    });
    try {
      final orderId = response.orderId ?? _pendingOrderId ?? '';
      _pendingOrderId = orderId.isEmpty ? _pendingOrderId : orderId;
      final api = await _authedApi();
      final confirmed = await api.confirm(
        orderId: orderId,
        paymentId: response.paymentId ?? '',
        signature: response.signature ?? '',
      );
      await _applyLeaseResult(confirmed, okLabel: 'Package activated.');
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error =
            'Payment may have succeeded, but confirm failed: $e. Tap Sync.';
        _paying = false;
      });
    } finally {
      if (mounted && _paying) setState(() => _paying = false);
    }
  }

  void _onError(PaymentFailureResponse response) {
    final code = response.code;
    final raw = response.message ?? '';
    final hint = code == null
        ? (raw.isEmpty ? 'Payment cancelled or failed' : raw)
        : 'Payment failed ($code): ${raw.isEmpty ? 'try again' : raw}';
    _syncPendingOrder(hint: hint);
  }

  void _onWallet(ExternalWalletResponse response) {
    setState(() => _paying = false);
  }

  @override
  Widget build(BuildContext context) {
    final status = _lease?['status']?.toString() ?? 'unenrolled';
    final paidUntil = _lease?['paid_until']?.toString();
    final lastPkg = _lastPackageMonths;
    final rows = _packageRows;
    final selectedPrice = _priceFor(_months);
    final canPay = _isEnabled(_months) && !_paying;

    return Scaffold(
      backgroundColor: ThunderColors.paperWhite,
      appBar: AppBar(
        title: const Text('SUBSCRIPTION'),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.fromLTRB(20, 16, 20, 32),
              children: [
                if (_error != null) ...[
                  _banner(_error!, error: true),
                  const SizedBox(height: 14),
                ],
                _statusHero(
                  status: status,
                  paidUntil: paidUntil,
                  lastPkg: lastPkg,
                ),
                if (_isPurchase) ...[
                  const SizedBox(height: 22),
                  Text('OWNERSHIP', style: labelCaps(context)),
                  const SizedBox(height: 8),
                  _banner(
                    'This Thunder XE1 was purchased outright. '
                    'No rental recharge is required.',
                  ),
                  TextButton(
                    onPressed: _loading ? null : _reload,
                    child: const Text('Refresh'),
                  ),
                ] else ...[
                const SizedBox(height: 22),
                Text(
                  _active ? 'RECHARGE PACKAGE' : 'CHOOSE PACKAGE',
                  style: labelCaps(context),
                ),
                const SizedBox(height: 6),
                Text(
                  _active
                      ? '2 months rent was taken as advance at install. '
                          'Recharge with 1, 3, or 6 months. '
                          'Monthly unlocks within 14 days of expiry.'
                      : 'Pick a plan. Prices include tax.',
                  style: const TextStyle(
                    color: ThunderColors.textMuted,
                    fontSize: 13,
                    height: 1.35,
                  ),
                ),
                const SizedBox(height: 14),
                ...rows.map((row) {
                  final m = row['months'] as int;
                  final price = row['amount_inr'] as int;
                  final enabled = row['enabled'] == true;
                  final selected = _months == m && enabled;
                  final ink = enabled
                      ? ThunderColors.ink
                      : ThunderColors.textMuted.withValues(alpha: 0.55);
                  final muted = enabled
                      ? ThunderColors.textMuted
                      : ThunderColors.textMuted.withValues(alpha: 0.45);
                  return Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: Material(
                      color: enabled
                          ? Colors.white
                          : const Color(0xFFF3F1F0),
                      borderRadius: BorderRadius.circular(12),
                      child: InkWell(
                        borderRadius: BorderRadius.circular(12),
                        onTap: enabled
                            ? () {
                                setState(() => _months = m);
                                _reload();
                              }
                            : null,
                        child: Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 16,
                            vertical: 14,
                          ),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(12),
                            border: Border.all(
                              color: selected
                                  ? ThunderColors.ferrariRed
                                  : ThunderColors.border,
                              width: selected ? 1.6 : 1,
                            ),
                          ),
                          child: Row(
                            children: [
                              Icon(
                                selected
                                    ? Icons.radio_button_checked
                                    : Icons.radio_button_off,
                                color: selected
                                    ? ThunderColors.ferrariRed
                                    : muted,
                                size: 22,
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      _packageLabel(m),
                                      style: TextStyle(
                                        color: ink,
                                        fontWeight: FontWeight.w700,
                                        fontSize: 16,
                                      ),
                                    ),
                                    Text(
                                      !enabled && m == 1
                                          ? 'Unlocks within 14 days of expiry'
                                          : m == 1
                                              ? '₹$price / month'
                                              : '₹${(price / m).round()} / month avg',
                                      style: TextStyle(
                                        color: muted,
                                        fontSize: 12,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                              Text(
                                '₹$price',
                                style: TextStyle(
                                  color: selected
                                      ? ThunderColors.ferrariRed
                                      : ink,
                                  fontWeight: FontWeight.w800,
                                  fontSize: 18,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  );
                }),
                const SizedBox(height: 8),
                FilledButton(
                  onPressed: canPay ? _pay : null,
                  child: Text(
                    _paying
                        ? 'Opening Razorpay…'
                        : 'Pay ₹$selectedPrice · ${_packageLabel(_months)}',
                  ),
                ),
                if (_pendingOrderId != null)
                  TextButton(
                    onPressed: _paying ? null : () => _syncPendingOrder(),
                    child: const Text('Sync last payment'),
                  ),
                TextButton(
                  onPressed: _loading ? null : _reload,
                  child: const Text('Refresh'),
                ),
                ],
                ..._buildReceiptsSection(context),
              ],
            ),
    );
  }

  List<Map<String, dynamic>> get _receipts {
    final raw = _lease?['receipts'] ?? _lease?['payments'];
    if (raw is! List) return const [];
    final out = <Map<String, dynamic>>[];
    for (final item in raw) {
      if (item is Map<String, dynamic>) {
        out.add(item);
      } else if (item is Map) {
        out.add(Map<String, dynamic>.from(item));
      }
    }
    return out;
  }

  List<Widget> _buildReceiptsSection(BuildContext context) {
    final items = _receipts;
    if (items.isEmpty) return const [];
    return [
      const SizedBox(height: 22),
      Text('PAYMENT HISTORY & INVOICES', style: labelCaps(context)),
      const SizedBox(height: 8),
      ...items.map((r) {
        final invNo = '${r['invoice_no'] ?? ''}'.trim();
        final months = int.tryParse('${r['months'] ?? 0}') ?? 0;
        final amt = int.tryParse('${r['amount_inr'] ?? 0}') ?? 0;
        final method = '${r['method'] ?? 'paid'}'.toUpperCase();
        final date = _prettyUntil(r['at']?.toString());
        final invUrl = '${r['invoice_url'] ?? ''}'.trim();
        final termLabel =
            months == 0 ? 'Direct Purchase' : _packageLabel(months);
        return Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: ThunderColors.border),
            ),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '$termLabel · ₹$amt',
                        style: const TextStyle(
                          color: ThunderColors.ink,
                          fontWeight: FontWeight.w700,
                          fontSize: 15,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        [
                          if (invNo.isNotEmpty) invNo,
                          date,
                          method,
                        ].join(' · '),
                        style: const TextStyle(
                          color: ThunderColors.textMuted,
                          fontSize: 12,
                        ),
                      ),
                    ],
                  ),
                ),
                if (invUrl.isNotEmpty)
                  OutlinedButton.icon(
                    onPressed: () => _openInvoiceSheet(invUrl),
                    style: OutlinedButton.styleFrom(
                      minimumSize: const Size(0, 36),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 8,
                      ),
                      tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      visualDensity: VisualDensity.compact,
                    ),
                    icon: const Icon(Icons.receipt_long_outlined, size: 16),
                    label: const Text('Invoice'),
                  ),
              ],
            ),
          ),
        );
      }),
    ];
  }

  Future<void> _openInvoiceSheet(String signedUrl) async {
    showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (_) => const Center(child: CircularProgressIndicator()),
    );
    Map<String, dynamic>? inv;
    String? err;
    try {
      inv = await _api.fetchInvoice(signedUrl);
    } catch (e) {
      err = e.toString();
    }
    if (!mounted) return;
    Navigator.of(context, rootNavigator: true).pop();
    if (err != null || inv == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(err ?? 'Could not load invoice'),
          backgroundColor: ThunderColors.danger,
        ),
      );
      return;
    }
    final data = inv;
    final seller = (data['seller'] as Map?) ?? const {};
    final buyer = (data['buyer'] as Map?) ?? const {};
    final line = (data['line_item'] as Map?) ?? const {};
    final tax = (data['tax'] as Map?) ?? const {};
    final intra = data['intra_state'] == true;
    final pdfUrl = '${data['invoice_url'] ?? signedUrl}';

    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.white,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(18)),
      ),
      builder: (ctx) {
        return DraggableScrollableSheet(
          expand: false,
          initialChildSize: 0.78,
          minChildSize: 0.5,
          maxChildSize: 0.94,
          builder: (_, scrollCtrl) => ListView(
            controller: scrollCtrl,
            padding: const EdgeInsets.fromLTRB(20, 16, 20, 28),
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'TAX INVOICE · ${data['invoice_no'] ?? ''}',
                      style: const TextStyle(
                        fontWeight: FontWeight.w800,
                        fontSize: 15,
                        color: ThunderColors.ferrariRed,
                      ),
                    ),
                  ),
                  IconButton(
                    onPressed: () => Navigator.pop(ctx),
                    icon: const Icon(Icons.close),
                  ),
                ],
              ),
              Text(
                '${seller['legal_name'] ?? 'AXONYX QUANTUM PRIVATE LIMITED'}',
                style: const TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: 16,
                  color: ThunderColors.ink,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                '${seller['address_line1'] ?? ''}\n${seller['address_line2'] ?? ''}',
                style: const TextStyle(
                  fontSize: 12,
                  color: ThunderColors.textMuted,
                  height: 1.35,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                'GSTIN: ${seller['gstin'] ?? '37ABECA2750K1ZL'} · '
                'CIN: ${seller['cin'] ?? 'U62091AP2025PTC122476'}\n'
                'PAN: ${seller['pan'] ?? 'ABECA2750K'}',
                style: const TextStyle(
                  fontSize: 11.5,
                  fontWeight: FontWeight.w600,
                  color: ThunderColors.ink,
                  height: 1.4,
                ),
              ),
              const Divider(height: 24),
              Text(
                'Billed To: ${buyer['name'] ?? 'Customer'}'
                '${(buyer['city']?.toString() ?? '').isNotEmpty ? ' · ${buyer['city']}' : ''}',
                style: const TextStyle(
                  fontWeight: FontWeight.w700,
                  fontSize: 14,
                ),
              ),
              Text(
                'Date: ${data['invoice_date'] ?? ''} · '
                'Place of Supply: ${buyer['state'] ?? 'Andhra Pradesh'} (${buyer['state_code'] ?? '37'})',
                style: const TextStyle(
                  fontSize: 12,
                  color: ThunderColors.textMuted,
                ),
              ),
              if ((buyer['gstin']?.toString() ?? '').isNotEmpty)
                Text(
                  'Customer GSTIN: ${buyer['gstin']}',
                  style: const TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              const Divider(height: 24),
              Text(
                '${line['description'] ?? 'Thunder XE1'}',
                style: const TextStyle(
                  fontWeight: FontWeight.w700,
                  fontSize: 14,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                '${line['code_type'] ?? 'SAC'}: ${line['sac_hsn'] ?? ''} · '
                'Qty: ${line['quantity_label'] ?? ''}',
                style: const TextStyle(
                  fontSize: 12,
                  color: ThunderColors.textMuted,
                ),
              ),
              const SizedBox(height: 14),
              _invRow('Taxable Value', '₹${tax['taxable_inr'] ?? 0}'),
              if (intra) ...[
                _invRow('CGST (9%)', '₹${tax['cgst_inr'] ?? 0}'),
                _invRow('SGST (9%)', '₹${tax['sgst_inr'] ?? 0}'),
              ] else
                _invRow('IGST (18%)', '₹${tax['igst_inr'] ?? 0}'),
              const Divider(height: 18),
              _invRow(
                'Total Invoice Value',
                '₹${tax['total_inr'] ?? 0}',
                bold: true,
              ),
              const SizedBox(height: 6),
              Text(
                '${data['amount_in_words'] ?? ''}',
                style: const TextStyle(
                  fontSize: 12,
                  fontStyle: FontStyle.italic,
                  color: ThunderColors.textMuted,
                ),
              ),
              const SizedBox(height: 18),
              FilledButton.icon(
                onPressed: () async {
                  await Clipboard.setData(ClipboardData(text: pdfUrl));
                  if (ctx.mounted) {
                    Navigator.pop(ctx);
                  }
                  if (mounted) {
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(
                        content: Text(
                          'Copied printable PDF invoice link — paste in browser or WhatsApp.',
                        ),
                      ),
                    );
                  }
                },
                icon: const Icon(Icons.copy, size: 18),
                label: const Text('Copy Printable PDF Invoice Link'),
              ),
            ],
          ),
        );
      },
    );
  }

  Widget _invRow(String label, String value, {bool bold = false}) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Text(
            label,
            style: TextStyle(
              fontSize: bold ? 15 : 13,
              fontWeight: bold ? FontWeight.w800 : FontWeight.w500,
              color: bold ? ThunderColors.ink : ThunderColors.textMuted,
            ),
          ),
          Text(
            value,
            style: TextStyle(
              fontSize: bold ? 16 : 13,
              fontWeight: bold ? FontWeight.w800 : FontWeight.w600,
              color: ThunderColors.ink,
            ),
          ),
        ],
      ),
    );
  }

  Widget _statusHero({
    required String status,
    required String? paidUntil,
    required int lastPkg,
  }) {
    final active = status == 'active' && _remaining.inSeconds > 0;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: active
              ? const [Color(0xFF5C1A1A), Color(0xFF8B2222)]
              : const [Color(0xFF3A3331), Color(0xFF5C1A1A)],
        ),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  _visionId.isEmpty ? 'Thunder XE1' : _visionId,
                  style: const TextStyle(
                    color: Colors.white,
                    fontWeight: FontWeight.w700,
                    fontSize: 18,
                  ),
                ),
              ),
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(
                  color: Colors.white.withValues(alpha: 0.15),
                  borderRadius: BorderRadius.circular(20),
                ),
                child: Text(
                  status.toUpperCase(),
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 11,
                    fontWeight: FontWeight.w700,
                    letterSpacing: 0.6,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 18),
          Text(
            _isPurchase
                ? 'DIRECT PURCHASE'
                : active
                    ? 'PACKAGE ACTIVE'
                    : 'NO ACTIVE PACKAGE',
            style: TextStyle(
              color: Colors.white.withValues(alpha: 0.7),
              fontSize: 11,
              fontWeight: FontWeight.w600,
              letterSpacing: 1.1,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            _isPurchase
                ? 'Owned'
                : active
                    ? (lastPkg >= 2
                        ? '2 months advance'
                        : lastPkg > 0
                            ? _packageLabel(lastPkg)
                            : 'Subscription')
                    : 'Select a plan below',
            style: const TextStyle(
              color: Colors.white,
              fontSize: 22,
              fontWeight: FontWeight.w800,
            ),
          ),
          if (_isPurchase) ...[
            const SizedBox(height: 16),
            Text(
              'No rental expiry — fire stays enabled.',
              style: TextStyle(
                color: Colors.white.withValues(alpha: 0.8),
                fontSize: 13,
              ),
            ),
          ] else if (active) ...[
            const SizedBox(height: 16),
            Text(
              'Time remaining',
              style: TextStyle(
                color: Colors.white.withValues(alpha: 0.7),
                fontSize: 12,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              _fmtCountdown(_remaining),
              style: const TextStyle(
                color: Colors.white,
                fontSize: 28,
                fontWeight: FontWeight.w800,
                letterSpacing: 0.5,
                fontFeatures: [FontFeature.tabularFigures()],
              ),
            ),
            const SizedBox(height: 4),
            Text(
              'Valid until ${_prettyUntil(paidUntil)}',
              style: TextStyle(
                color: Colors.white.withValues(alpha: 0.75),
                fontSize: 13,
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _banner(String text, {bool error = false}) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: error ? const Color(0xFFF8E8E8) : Colors.white,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(
          color: error ? ThunderColors.danger : ThunderColors.border,
        ),
      ),
      child: Text(
        text,
        style: TextStyle(
          color: error ? ThunderColors.danger : ThunderColors.ink,
          fontSize: 13,
        ),
      ),
    );
  }
}
