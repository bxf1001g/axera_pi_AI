import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';

import '../models/vision_node.dart';
import '../storage/device_roster.dart';
import 'google_auth.dart';

/// One Thunder box this Google account has opened.
class LinkedDevice {
  const LinkedDevice({
    required this.deviceId,
    required this.operatorName,
    required this.createdAt,
    required this.updatedAt,
    this.pairingCode = '',
  });

  final String deviceId;
  final String operatorName;
  final DateTime createdAt;
  final DateTime updatedAt;
  final String pairingCode;

  factory LinkedDevice.fromFirestore(DocumentSnapshot<Map<String, dynamic>> doc) {
    final data = doc.data() ?? <String, dynamic>{};
    return LinkedDevice(
      deviceId: data['deviceId'] as String? ?? doc.id,
      operatorName: data['operatorName'] as String? ?? '',
      pairingCode: (data['pairingCode'] as String? ?? '').trim().toUpperCase(),
      createdAt: _date(data['createdAt']),
      updatedAt: _date(data['updatedAt']),
    );
  }

  Map<String, dynamic> toCreate() {
    return {
      'deviceId': deviceId,
      'operatorName': operatorName,
      'createdAt': FieldValue.serverTimestamp(),
      'updatedAt': FieldValue.serverTimestamp(),
    };
  }

  Map<String, dynamic> toUpdate() {
    return {
      'operatorName': operatorName,
      'pairingCode': FieldValue.delete(),
      'updatedAt': FieldValue.serverTimestamp(),
    };
  }
}

/// The signed-in person, stored so a later admin screen can list accounts.
class FleetUser {
  const FleetUser({
    required this.uid,
    required this.email,
    required this.displayName,
    required this.photoUrl,
    required this.createdAt,
    required this.updatedAt,
  });

  final String uid;
  final String email;
  final String displayName;
  final String photoUrl;
  final DateTime createdAt;
  final DateTime updatedAt;

  factory FleetUser.fromFirestore(DocumentSnapshot<Map<String, dynamic>> doc) {
    final data = doc.data() ?? <String, dynamic>{};
    return FleetUser(
      uid: data['uid'] as String? ?? doc.id,
      email: data['email'] as String? ?? '',
      displayName: data['displayName'] as String? ?? '',
      photoUrl: data['photoUrl'] as String? ?? '',
      createdAt: _date(data['createdAt']),
      updatedAt: _date(data['updatedAt']),
    );
  }

  Map<String, dynamic> toCreate() {
    return {
      'uid': uid,
      'email': email,
      'displayName': displayName,
      'photoUrl': photoUrl,
      'createdAt': FieldValue.serverTimestamp(),
      'updatedAt': FieldValue.serverTimestamp(),
    };
  }

  Map<String, dynamic> toUpdate() {
    return {
      'email': email,
      'displayName': displayName,
      'photoUrl': photoUrl,
      'updatedAt': FieldValue.serverTimestamp(),
    };
  }
}

DateTime _date(Object? value) {
  if (value is Timestamp) return value.toDate();
  return DateTime.fromMillisecondsSinceEpoch(0);
}

/// Writes the Google account and the Thunder device ids it has opened.
///
/// A failed write never blocks the farm screens. The pond Wi-Fi often has
/// no route to the internet.
class FleetDirectory {
  FleetDirectory._();

  static String? _lastDeviceKey;
  static String? _statusKey;
  static DateTime? _statusSentAt;

  static final _deviceId = RegExp(r'^VN-[A-F0-9]{8}$');

  /// Devices already linked on this phone. The pairing code stays on the phone.
  static List<LinkedDevice> linksFor({
    VisionNode? vision,
    required String operatorName,
    required List<PairedDevice> roster,
  }) {
    final now = DateTime.now();
    final byId = <String, LinkedDevice>{};
    void add(String id, String name) {
      final deviceId = id.trim().toUpperCase();
      if (!_deviceId.hasMatch(deviceId)) return;
      final previous = byId[deviceId];
      byId[deviceId] = LinkedDevice(
        deviceId: deviceId,
        operatorName: _clip(name.isNotEmpty ? name : (previous?.operatorName ?? ''), 60),
        createdAt: now,
        updatedAt: now,
      );
    }

    for (final device in roster) {
      add(device.visionId, device.operatorName);
    }
    if (vision != null) {
      add(vision.id, operatorName);
    }
    return byId.values.toList();
  }

  /// Devices saved for the signed-in Google account, newest first.
  static Future<List<LinkedDevice>> loadDevices() async {
    final user = GoogleAuth.currentUser;
    if (user == null) return [];
    final snap = await FirebaseFirestore.instance
        .collection('users')
        .doc(user.uid)
        .collection('devices')
        .get();
    final devices = snap.docs.map(LinkedDevice.fromFirestore).toList();
    devices.sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
    return devices;
  }

  static Future<bool> saveSignedInUser() async {
    final user = GoogleAuth.currentUser;
    if (user == null) return false;
    final profile = _profile(user);
    if (profile == null) return false;
    final doc = FirebaseFirestore.instance.collection('users').doc(user.uid);
    final snap = await doc.get();
    if (!snap.exists) {
      await doc.set(profile.toCreate());
    } else {
      await doc.update(profile.toUpdate());
    }
    return true;
  }

  static void resetMemory() {
    _lastDeviceKey = null;
    _statusKey = null;
    _statusSentAt = null;
  }

  /// True when the account record now includes these devices.
  static Future<bool> rememberDevices(List<LinkedDevice> devices) async {
    if (!GoogleAuth.ready || GoogleAuth.currentUser == null) return false;
    final cleaned = <LinkedDevice>[];
    final seen = <String>{};
    for (final device in devices) {
      final id = device.deviceId.trim().toUpperCase();
      if (!_deviceId.hasMatch(id) || !seen.add(id)) continue;
      cleaned.add(
        LinkedDevice(
          deviceId: id,
          operatorName: _clip(device.operatorName, 60),
          createdAt: device.createdAt,
          updatedAt: device.updatedAt,
        ),
      );
    }
    final key = cleaned.map((d) => '${d.deviceId}|${d.operatorName}').join(';');
    if (key == _lastDeviceKey) return true;
    try {
      await saveSignedInUser();
      final uid = GoogleAuth.currentUser!.uid;
      final col = FirebaseFirestore.instance
          .collection('users')
          .doc(uid)
          .collection('devices');
      for (final device in cleaned) {
        final doc = col.doc(device.deviceId);
        final snap = await doc.get();
        if (!snap.exists) {
          await doc.set(device.toCreate());
        } else {
          await doc.update(device.toUpdate());
        }
      }
      _lastDeviceKey = key;
      return true;
    } catch (_) {
      // Tried while the phone had no internet. The next open will try again.
      return false;
    }
  }

  /// Writes online or offline for the open box. Repeats of the same state
  /// wait a minute, so the dashboard poll does not write on every check.
  /// An admin screen should treat `online` as live only while `statusAt`
  /// is within the last 2 minutes. After that the phone has stopped reporting.
  static Future<void> reportStatus({
    required String deviceId,
    required bool online,
    required String link,
  }) async {
    if (!GoogleAuth.ready) return;
    final user = GoogleAuth.currentUser;
    if (user == null) return;
    final id = deviceId.trim().toUpperCase();
    if (!_deviceId.hasMatch(id)) return;
    final safeLink = link == '4g' || link == 'wifi' ? link : 'unknown';
    final status = online ? 'online' : 'offline';
    final key = '$id|$status|$safeLink';
    final now = DateTime.now();
    if (key == _statusKey &&
        _statusSentAt != null &&
        now.difference(_statusSentAt!) < const Duration(seconds: 60)) {
      return;
    }
    try {
      await FirebaseFirestore.instance
          .collection('fleet')
          .doc('${user.uid}_$id')
          .set({
        'deviceId': id,
        'ownerUid': user.uid,
        'status': status,
        'link': safeLink,
        'statusAt': FieldValue.serverTimestamp(),
      });
      _statusKey = key;
      _statusSentAt = now;
    } catch (_) {}
  }

  /// Removes the Google account's Thunder profile. Does not delete billing
  /// invoices. Caller must still be signed in.
  static Future<void> deleteSignedInAccount() async {
    final user = GoogleAuth.currentUser;
    if (user == null) {
      throw StateError('Sign in before deleting the account.');
    }
    final db = FirebaseFirestore.instance;
    final devices = await db
        .collection('users')
        .doc(user.uid)
        .collection('devices')
        .get();
    for (final doc in devices.docs) {
      await doc.reference.delete();
      await db.collection('fleet').doc('${user.uid}_${doc.id}').delete();
    }
    final userDoc = db.collection('users').doc(user.uid);
    final snap = await userDoc.get();
    if (snap.exists) await userDoc.delete();
    resetMemory();
  }

  static Future<void> forgetDevice(String deviceId) async {
    final id = deviceId.trim().toUpperCase();
    _lastDeviceKey = null;
    _statusKey = null;
    _statusSentAt = null;
    final user = GoogleAuth.currentUser;
    if (user == null || !_deviceId.hasMatch(id)) return;
    try {
      final db = FirebaseFirestore.instance;
      await db
          .collection('users')
          .doc(user.uid)
          .collection('devices')
          .doc(id)
          .delete();
      await db.collection('fleet').doc('${user.uid}_$id').delete();
    } catch (_) {}
  }

  static FleetUser? _profile(User user) {
    final email = user.email ?? '';
    if (email.isEmpty || email.length > 200) return null;
    final photo = user.photoURL ?? '';
    return FleetUser(
      uid: user.uid,
      email: email,
      displayName: _clip(user.displayName ?? '', 120),
      photoUrl: photo.startsWith('https://') && photo.length <= 2048 ? photo : '',
      createdAt: DateTime.now(),
      updatedAt: DateTime.now(),
    );
  }

  static String _clip(String value, int max) {
    final trimmed = value.trim();
    if (trimmed.length <= max) return trimmed;
    return trimmed.substring(0, max);
  }
}
