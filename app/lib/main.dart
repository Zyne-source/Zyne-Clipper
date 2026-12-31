import 'dart:async';
import 'dart:io';
import 'package:dio/dio.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';

void main() => runApp(const ZyneClipperApp());

class ZyneClipperApp extends StatelessWidget {
  const ZyneClipperApp({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    title: 'Zyne Clipper',
    theme: ThemeData(
      brightness: Brightness.dark,
      scaffoldBackgroundColor: const Color(0xFF080910),
      colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF8B5CF6), brightness: Brightness.dark),
      useMaterial3: true,
    ),
    home: const HomeScreen(),
  );
}

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});
  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final _apiController = TextEditingController();
  final _keyController = TextEditingController();
  final _youtubeController = TextEditingController();
  final _dio = Dio(BaseOptions(connectTimeout: const Duration(seconds: 30), receiveTimeout: const Duration(minutes: 10)));
  String? _videoPath, _videoName, _jobId, _downloadUrl;
  List<Map<String, dynamic>> _clips = [];
  String _status = 'Pilih video untuk memulai';
  bool _busy = false;
  double? _progress;
  Timer? _poller;

  String get _base => _apiController.text.trim().replaceAll(RegExp(r'/+$'), '');
  Options get _headers => Options(headers: _keyController.text.trim().isEmpty ? {} : {'X-API-Key': _keyController.text.trim()});

  @override
  void dispose() {
    _poller?.cancel();
    _apiController.dispose();
    _keyController.dispose();
    _youtubeController.dispose();
    super.dispose();
  }

  Future<void> _settings() async {
    if (_apiController.text.isEmpty) _apiController.text = 'https://your-api.example.com';
    await showDialog<void>(context: context, builder: (ctx) => AlertDialog(
      title: const Text('Pengaturan server'),
      content: Column(mainAxisSize: MainAxisSize.min, children: [
        TextField(controller: _apiController, decoration: const InputDecoration(labelText: 'API base URL', hintText: 'https://api.example.com')),
        const SizedBox(height: 12),
        TextField(controller: _keyController, obscureText: true, decoration: const InputDecoration(labelText: 'API key')),
      ]),
      actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Selesai'))],
    ));
    if (mounted) setState(() {});
  }

  Future<void> _pickVideo() async {
    final result = await FilePicker.platform.pickFiles(type: FileType.video);
    if (result == null || result.files.single.path == null) return;
    setState(() {
      _videoPath = result.files.single.path;
      _videoName = result.files.single.name;
      _jobId = null; _downloadUrl = null; _clips = []; _status = 'Video siap diunggah'; _progress = null;
    });
  }

  Future<void> _start() async {
    if (_videoPath == null || _base.isEmpty || _base.contains('your-api.example.com')) {
      _show('Pilih video dan atur alamat API server terlebih dahulu.'); return;
    }
    setState(() { _busy = true; _status = 'Mengunggah video…'; _progress = null; });
    try {
      final response = await _dio.post('$_base/jobs',
        data: FormData.fromMap({'file': await MultipartFile.fromFile(_videoPath!, filename: _videoName), 'source_url': _youtubeController.text.trim()}),
        options: _headers.copyWith(contentType: 'multipart/form-data'),
        onSendProgress: (sent, total) { if (total > 0 && mounted) setState(() => _progress = sent / total); },
      );
      _jobId = response.data['id']?.toString();
      if (_jobId == null) throw Exception('Server tidak mengirim ID pekerjaan.');
      setState(() { _status = 'Video diterima. Menunggu proses AI…'; _progress = null; });
      _poller?.cancel();
      _poller = Timer.periodic(const Duration(seconds: 4), (_) => _checkJob());
      await _checkJob();
    } catch (e) { setState(() { _status = 'Gagal: $e'; _busy = false; }); }
  }

  Future<void> _checkJob() async {
    if (_jobId == null) return;
    try {
      final r = await _dio.get('$_base/jobs/$_jobId', options: _headers);
      final data = r.data as Map;
      final state = data['status']?.toString() ?? 'processing';
      if (!mounted) return;
      setState(() {
        _status = data['message']?.toString() ?? state;
        if (state == 'completed') { _downloadUrl = data['download_url']?.toString(); _clips = List<Map<String, dynamic>>.from((data['clips'] as List? ?? []).map((e) => Map<String, dynamic>.from(e as Map))); _busy = false; _poller?.cancel(); }
        if (state == 'failed') { _busy = false; _poller?.cancel(); }
      });
    } catch (e) { if (mounted) setState(() => _status = 'Memeriksa server: $e'); }
  }

  Future<void> _download(String? relativeUrl, int index) async {
    if (relativeUrl == null) return;
    try {
      final url = relativeUrl.startsWith('http') ? relativeUrl : '$_base$relativeUrl';
      final dir = Directory('/storage/emulated/0/Download');
      if (!await dir.exists()) await dir.create(recursive: true);
      final path = '${dir.path}/ZyneClip_${index}_${DateTime.now().millisecondsSinceEpoch}.mp4';
      await _dio.download(url, path, options: _headers);
      _show('Clip $index tersimpan di folder Download.');
    } catch (e) { _show('Unduhan gagal: $e'); }
  }

  void _show(String message) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('ZYNE CLIPPER', style: TextStyle(fontWeight: FontWeight.w900, letterSpacing: 2)),
      actions: [IconButton(onPressed: _settings, icon: const Icon(Icons.tune_rounded))]),
    body: SafeArea(child: ListView(padding: const EdgeInsets.all(20), children: [
      Container(padding: const EdgeInsets.all(22), decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(24),
        gradient: const LinearGradient(colors: [Color(0xFF241542), Color(0xFF101827)], begin: Alignment.topLeft, end: Alignment.bottomRight),
        border: Border.all(color: const Color(0xFF7653B8).withValues(alpha: .35))),
        child: const Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('VIDEO → HIGHLIGHTS', style: TextStyle(color: Color(0xFFC4B5FD), fontSize: 11, letterSpacing: 2, fontWeight: FontWeight.bold)),
          SizedBox(height: 12),
          Text('Momen terbaik.\nDipotong otomatis.', style: TextStyle(fontSize: 27, height: 1.15, fontWeight: FontWeight.w800)),
          SizedBox(height: 10),
          Text('AI bekerja di server. HP kamu tetap ringan.', style: TextStyle(color: Colors.white70)),
        ])),
      const SizedBox(height: 24),
      const Text('SUMBER VIDEO', style: TextStyle(fontSize: 11, letterSpacing: 1.6, color: Color(0xFFA78BFA), fontWeight: FontWeight.bold)),
      const SizedBox(height: 10),
      InkWell(onTap: _busy ? null : _pickVideo, borderRadius: BorderRadius.circular(20),
        child: Container(padding: const EdgeInsets.all(22), decoration: BoxDecoration(color: const Color(0xFF121522), borderRadius: BorderRadius.circular(20), border: Border.all(color: const Color(0xFF303448))),
          child: Row(children: [
            const Icon(Icons.video_file_rounded, size: 34, color: Color(0xFF9B7BFF)), const SizedBox(width: 14),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(_videoName ?? 'Pilih file video', style: const TextStyle(fontWeight: FontWeight.bold)),
              const SizedBox(height: 4), const Text('MP4 • MOV • MKV', style: TextStyle(color: Colors.white54, fontSize: 12)),
            ])),
            const Icon(Icons.add_circle_outline_rounded, color: Colors.white70),
          ]))),
      const SizedBox(height: 14),
      TextField(
        controller: _youtubeController,
        enabled: !_busy,
        keyboardType: TextInputType.url,
        decoration: InputDecoration(
          labelText: 'Link YouTube (opsional)',
          hintText: 'https://youtu.be/...',
          prefixIcon: const Icon(Icons.link_rounded),
          filled: true,
          fillColor: const Color(0xFF121522),
          border: OutlineInputBorder(borderRadius: BorderRadius.circular(16)),
        ),
      ),
      const SizedBox(height: 6),
      const Text(
        'Link hanya disimpan sebagai referensi. Untuk memproses video YouTube, unggah file sumber asli yang kamu miliki atau berizin untuk digunakan.',
        style: TextStyle(color: Colors.white38, fontSize: 11, height: 1.45),
      ),
      const SizedBox(height: 16),
      FilledButton.icon(onPressed: _busy ? null : _start, icon: const Icon(Icons.auto_awesome_rounded),
        label: Text(_busy ? 'SEDANG DIPROSES' : 'BUAT CLIP OTOMATIS'),
        style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(54), backgroundColor: const Color(0xFF7952D8), foregroundColor: Colors.white, shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)))),
      const SizedBox(height: 24),
      Container(padding: const EdgeInsets.all(18), decoration: BoxDecoration(color: const Color(0xFF11131D), borderRadius: BorderRadius.circular(18), border: Border.all(color: const Color(0xFF292D3C))),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('STATUS PEKERJAAN', style: TextStyle(color: Color(0xFFA78BFA), fontSize: 11, letterSpacing: 1.5, fontWeight: FontWeight.bold)),
          const SizedBox(height: 10), Text(_status),
          if (_progress != null) ...[const SizedBox(height: 12), LinearProgressIndicator(value: _progress, color: const Color(0xFF9B7BFF))],
          if (_busy && _progress == null) ...[const SizedBox(height: 12), const LinearProgressIndicator()],
          if (_clips.isNotEmpty) ...[
            const SizedBox(height: 14),
            const Text('HASIL KLIP', style: TextStyle(color: Color(0xFFA78BFA), fontSize: 11, letterSpacing: 1.5, fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            ..._clips.asMap().entries.map((entry) {
              final index = entry.key;
              final clip = entry.value;
              final score = clip["score"] ?? 0;
              final reason = clip["reason"]?.toString() ?? "AI highlight";
              final url = clip["url"]?.toString();
              return Container(
                margin: const EdgeInsets.only(bottom: 10),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(color: const Color(0xFF191B29), borderRadius: BorderRadius.circular(14)),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('CLIP ${index + 1} • ${score}/100', style: const TextStyle(fontWeight: FontWeight.bold, color: Color(0xFFC4B5FD))),
                  const SizedBox(height: 4),
                  Text(reason, style: const TextStyle(color: Colors.white70, fontSize: 12)),
                  const SizedBox(height: 8),
                  SizedBox(width: double.infinity, child: OutlinedButton.icon(
                    onPressed: () => _download(url, index + 1),
                    icon: const Icon(Icons.download_rounded),
                    label: Text('SIMPAN CLIP ${index + 1}'),
                  )),
                ]),
              );
            }),
          ],
        ])),
      const SizedBox(height: 18),
      const Text('Video diunggah ke server yang kamu konfigurasi. Gunakan hanya video yang kamu miliki atau punya izin untuk diproses.', style: TextStyle(color: Colors.white38, fontSize: 11, height: 1.5)),
    ])),
  );
}
