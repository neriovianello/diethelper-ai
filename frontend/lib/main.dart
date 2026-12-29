import 'dart:convert';
import 'package:material_ui/material_ui.dart';
import 'package:http/http.dart' as http;
import 'piano_page.dart';
import 'spesa_page.dart';
import 'profilo_page.dart';

void main() => runApp(const DietHelperApp());

class DietHelperApp extends StatelessWidget {
  const DietHelperApp({super.key});

  @override
  Widget build(BuildContext context) {
    const emerald = Color(0xFF10B981);
    const slateDark = Color(0xFF0F172A);

    return MaterialApp(
      debugShowCheckedModeBanner: false,
      title: 'DietHelper AI',
      theme: ThemeData(
        useMaterial3: true,
        scaffoldBackgroundColor: const Color(0xFFF8FAFC),
        colorScheme: ColorScheme.fromSeed(
          seedColor: emerald,
          primary: emerald,
          surface: Colors.white,
        ),
        appBarTheme: const AppBarTheme(
          backgroundColor: Colors.white,
          foregroundColor: slateDark,
          elevation: 0,
          scrolledUnderElevation: 0,
        ),
      ),
      home: const MenuPrincipale(),
    );
  }
}

class MenuPrincipale extends StatefulWidget {
  const MenuPrincipale({super.key});
  @override
  State<MenuPrincipale> createState() => _MenuPrincipaleState();
}

class _MenuPrincipaleState extends State<MenuPrincipale> {
  int schedaAttuale = 0;

  final GlobalKey<_DispensaPageState> _dispensaKey =
      GlobalKey<_DispensaPageState>();
  final GlobalKey<PianoPageState> _pianoKey = GlobalKey<PianoPageState>();
  final GlobalKey<SpesaPageState> _spesaKey = GlobalKey<SpesaPageState>();

  late final List<Widget> pagine = [
    DispensaPage(key: _dispensaKey),
    PianoPage(key: _pianoKey),
    SpesaPage(key: _spesaKey),
    const ProfiloPage(),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: IndexedStack(
        index: schedaAttuale,
        children: pagine,
      ),

      // Barra di navigazione (4 schede) 
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 6, 12, 12),
          child: Center(
            heightFactor: 1.0,
            child: Container(
              constraints: const BoxConstraints(maxWidth: 640),
              padding: const EdgeInsets.all(6),
              decoration: BoxDecoration(
                color: const Color(0xFF0F172A),
                borderRadius: BorderRadius.circular(24),
                boxShadow: [
                  BoxShadow(
                    color: const Color(0xFF0F172A).withValues(alpha: 0.18),
                    blurRadius: 20,
                    offset: const Offset(0, 8),
                  ),
                ],
              ),
              child: Row(
                children: [
                  _navItem(
                    indice: 0,
                    iconaAttiva: Icons.kitchen_rounded,
                    iconaInattiva: Icons.kitchen_outlined,
                    etichetta: 'Dispensa',
                  ),
                  const SizedBox(width: 4),
                  _navItem(
                    indice: 1,
                    iconaAttiva: Icons.calendar_month_rounded,
                    iconaInattiva: Icons.calendar_month_outlined,
                    etichetta: 'Piano 7gg',
                  ),
                  const SizedBox(width: 4),
                  _navItem(
                    indice: 2,
                    iconaAttiva: Icons.shopping_cart_rounded,
                    iconaInattiva: Icons.shopping_cart_outlined,
                    etichetta: 'Spesa',
                  ),
                  const SizedBox(width: 4),
                  _navItem(
                    indice: 3,
                    iconaAttiva: Icons.group_rounded,
                    iconaInattiva: Icons.group_outlined,
                    etichetta: 'Profilo',
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _navItem({
    required int indice,
    required IconData iconaAttiva,
    required IconData iconaInattiva,
    required String etichetta,
  }) {
    final bool selezionato = schedaAttuale == indice;
    const emerald = Color(0xFF10B981);

    return Expanded(
      child: GestureDetector(
        onTap: () {
          setState(() => schedaAttuale = indice);
          if (indice == 0) {
            _dispensaKey.currentState?.caricaDispensa();
          } else if (indice == 1) {
            _pianoKey.currentState?.caricaMembri();
          } else if (indice == 2) {
            _spesaKey.currentState?.caricaListaSpesa();
          }
        },
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOutCubic,
          padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 4),
          decoration: BoxDecoration(
            color: selezionato ? emerald : Colors.transparent,
            borderRadius: BorderRadius.circular(18),
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                selezionato ? iconaAttiva : iconaInattiva,
                color: selezionato ? Colors.white : const Color(0xFF94A3B8),
                size: 20,
              ),
              const SizedBox(height: 2),
              Text(
                etichetta,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: selezionato ? Colors.white : const Color(0xFF94A3B8),
                  fontWeight: selezionato ? FontWeight.w700 : FontWeight.w500,
                  fontSize: 11,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class DispensaPage extends StatefulWidget {
  const DispensaPage({super.key});
  @override
  State<DispensaPage> createState() => _DispensaPageState();
}

class _DispensaPageState extends State<DispensaPage> {
  List ingredienti = [];
  bool caricamento = true;
  String? erroreCaricamento;

  @override
  void initState() {
    super.initState();
    caricaDispensa();
  }

  String _estraiDettaglioErrore(http.Response res, String fallback) {
    try {
      final decoded = jsonDecode(res.body);
      if (decoded is Map && decoded['detail'] != null) {
        return decoded['detail'].toString();
      }
    } catch (_) {}
    return fallback;
  }

  Future<void> svuotaDispensa() async {
    final bool? conferma = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Svuota dispensa'),
        content: const Text(
          'Vuoi eliminare definitivamente tutti gli alimenti presenti in dispensa?',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Annulla'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            style: FilledButton.styleFrom(backgroundColor: const Color(0xFFEF4444)),
            child: const Text('Svuota tutto'),
          ),
        ],
      ),
    );

    if (conferma != true || !mounted) return;

    try {
      final res = await http.delete(Uri.parse('http://127.0.0.1:8000/dispensa/svuota'));
      if (!mounted) return;
      if (res.statusCode == 200) {
        await caricaDispensa();
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Dispensa svuotata completamente.'),
            backgroundColor: Color(0xFF10B981),
          ),
        );
      } else {
        final dettaglio = _estraiDettaglioErrore(res, 'Errore backend (${res.statusCode})');
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(dettaglio),
            backgroundColor: const Color(0xFFF59E0B),
          ),
        );
      }
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Errore di connessione al server Python.'),
          backgroundColor: Color(0xFFEF4444),
        ),
      );
    }
  }

  Future<void> caricaDispensa() async {
    setState(() {
      caricamento = true;
      erroreCaricamento = null;
    });
    try {
      final url = Uri.parse('http://127.0.0.1:8000/dispensa');
      final risposta = await http.get(url);
      if (!mounted) return;
      if (risposta.statusCode == 200) {
        setState(() {
          ingredienti = jsonDecode(risposta.body);
          caricamento = false;
        });
      } else {
        final dettaglio = _estraiDettaglioErrore(
          risposta,
          'Errore backend (${risposta.statusCode})',
        );
        setState(() {
          erroreCaricamento = dettaglio;
          caricamento = false;
        });
      }
    } catch (_) {
      if (!mounted) return;
      setState(() {
        erroreCaricamento = 'Errore di connessione al server Python.';
        caricamento = false;
      });
    }
  }

  Future<void> apriConfezione(int id) async {
    try {
      final url = Uri.parse('http://127.0.0.1:8000/dispensa/$id/apri');
      final risposta = await http.patch(url);
      if (!mounted) return;
      if (risposta.statusCode == 200) {
        await caricaDispensa();
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Confezione aperta: scadenza PAO aggiornata.'),
            backgroundColor: Color(0xFF10B981),
            duration: Duration(seconds: 2),
          ),
        );
      } else if (risposta.statusCode == 409) {
        await caricaDispensa();
        if (!mounted) return;
        final dettaglio = _estraiDettaglioErrore(
          risposta,
          'Alimento modificato nel frattempo: dispensa aggiornata.',
        );
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(dettaglio),
            backgroundColor: const Color(0xFFF59E0B),
          ),
        );
      } else {
        final dettaglio = _estraiDettaglioErrore(
          risposta,
          'Errore backend (${risposta.statusCode})',
        );
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(dettaglio),
            backgroundColor: const Color(0xFFF59E0B),
          ),
        );
      }
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Errore di connessione al server Python.'),
          backgroundColor: Color(0xFFEF4444),
        ),
      );
    }
  }

  Future<void> segnaScaduto(int id) async {
    try {
      final url = Uri.parse('http://127.0.0.1:8000/dispensa/$id/spreco');
      final risposta = await http.delete(url);
      if (!mounted) return;
      if (risposta.statusCode == 200) {
        await caricaDispensa();
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Alimento registrato nello storico sprechi.'),
            backgroundColor: Color(0xFF0F172A),
            duration: Duration(seconds: 2),
          ),
        );
      } else if (risposta.statusCode == 409) {
        await caricaDispensa();
        if (!mounted) return;
        final dettaglio = _estraiDettaglioErrore(
          risposta,
          'Alimento già modificato o rimosso: dispensa aggiornata.',
        );
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(dettaglio),
            backgroundColor: const Color(0xFFF59E0B),
          ),
        );
      } else {
        final dettaglio = _estraiDettaglioErrore(
          risposta,
          'Errore backend (${risposta.statusCode})',
        );
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(dettaglio),
            backgroundColor: const Color(0xFFF59E0B),
          ),
        );
      }
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Errore di connessione al server Python.'),
          backgroundColor: Color(0xFFEF4444),
        ),
      );
    }
  }

  int _giorniAllaScadenza(String dataStr) {
    try {
      final scad = DateTime.parse(dataStr);
      final oggi = DateTime.now();
      final soloOggi = DateTime(oggi.year, oggi.month, oggi.day);
      return scad.difference(soloOggi).inDays;
    } catch (_) {
      return 99;
    }
  }

  Future<void> _mostraDialogAggiungi() async {
    final bool? salvato = await showDialog<bool>(
      context: context,
      builder: (_) => const _AggiungiAlimentoDialog(),
    );
    if (salvato == true && mounted) {
      await caricaDispensa();
    }
  }

  @override
  Widget build(BuildContext context) {
    final int aperteCount = ingredienti.where((e) => e['aperta'] == true).length;
    final int urgenzeCount = ingredienti
        .where((e) => _giorniAllaScadenza((e['scadenza'] ?? '').toString()) <= 3)
        .length;

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 920),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  // Header
                  Wrap(
                    alignment: WrapAlignment.spaceBetween,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    spacing: 12,
                    runSpacing: 12,
                    children: [
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Container(
                                padding: const EdgeInsets.all(8),
                                decoration: BoxDecoration(
                                  color: const Color(0xFF10B981).withValues(alpha: 0.15),
                                  borderRadius: BorderRadius.circular(10),
                                ),
                                child: const Icon(Icons.eco, color: Color(0xFF10B981), size: 22),
                              ),
                              const SizedBox(width: 10),
                              const Flexible(
                                child: Text(
                                  'La Tua Dispensa',
                                  style: TextStyle(
                                    fontSize: 22,
                                    fontWeight: FontWeight.w800,
                                    color: Color(0xFF0F172A),
                                    letterSpacing: -0.5,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 4),
                          const Text(
                            'Monitora scadenze, confezioni aperte (PAO) e riduci gli sprechi',
                            style: TextStyle(color: Color(0xFF64748B), fontSize: 13),
                          ),
                        ],
                      ),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          OutlinedButton.icon(
                            onPressed: ingredienti.isEmpty ? null : svuotaDispensa,
                            icon: const Icon(Icons.delete_sweep_rounded, size: 18),
                            label: const Text('Svuota', style: TextStyle(fontWeight: FontWeight.bold)),
                            style: OutlinedButton.styleFrom(
                              foregroundColor: const Color(0xFFEF4444),
                              side: const BorderSide(color: Color(0xFFFECACA)),
                              backgroundColor: const Color(0xFFFEF2F2),
                              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                            ),
                          ),
                          FilledButton.icon(
                            onPressed: _mostraDialogAggiungi,
                            icon: const Icon(Icons.add, size: 20),
                            label: const Text('Nuovo Alimento', style: TextStyle(fontWeight: FontWeight.bold)),
                            style: FilledButton.styleFrom(
                              backgroundColor: const Color(0xFF10B981),
                              foregroundColor: Colors.white,
                              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
                              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),

                  const SizedBox(height: 16),

                  // Riepilogo 
                  Row(
                    children: [
                      _kpiCard('Prodotti Totali', '${ingredienti.length}', Icons.inventory_2_outlined, const Color(0xFF0EA5E9)),
                      const SizedBox(width: 8),
                      _kpiCard('Confezioni Aperte', '$aperteCount', Icons.lock_open_rounded, const Color(0xFFF59E0B)),
                      const SizedBox(width: 8),
                      _kpiCard('In Scadenza', '$urgenzeCount', Icons.warning_amber_rounded, const Color(0xFFEF4444)),
                    ],
                  ),

                  const SizedBox(height: 18),

                  Expanded(
                    child: caricamento
                        ? const Center(child: CircularProgressIndicator())
                        : (erroreCaricamento != null && ingredienti.isEmpty)
                            ? Center(
                                child: Column(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    const Icon(Icons.cloud_off_rounded, size: 54, color: Color(0xFFEF4444)),
                                    const SizedBox(height: 12),
                                    Text(
                                      erroreCaricamento!,
                                      style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600, color: Color(0xFF0F172A)),
                                      textAlign: TextAlign.center,
                                    ),
                                    const SizedBox(height: 12),
                                    FilledButton.icon(
                                      onPressed: caricaDispensa,
                                      icon: const Icon(Icons.refresh_rounded, size: 18),
                                      label: const Text('Riprova'),
                                      style: FilledButton.styleFrom(
                                        backgroundColor: const Color(0xFF0F172A),
                                      ),
                                    ),
                                  ],
                                ),
                              )
                            : ingredienti.isEmpty
                                ? Center(
                                    child: Column(
                                      mainAxisSize: MainAxisSize.min,
                                      children: [
                                        Icon(Icons.kitchen_outlined, size: 56, color: Colors.grey.shade400),
                                        const SizedBox(height: 12),
                                        const Text('La dispensa è vuota', style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
                                        const Text('Clicca su "Nuovo Alimento" per iniziare', style: TextStyle(color: Color(0xFF64748B))),
                                      ],
                                    ),
                                  )
                                : ListView.separated(
                                    padding: const EdgeInsets.only(bottom: 16),
                                    itemCount: ingredienti.length,
                                    separatorBuilder: (_, _) => const SizedBox(height: 10),
                                    itemBuilder: (context, index) {
                                      final item = ingredienti[index];
                                      final bool sfuso = item['sfuso'] == true;
                                      final bool aperta = item['aperta'] ?? false;
                                      final String nomeItem = (item['nome'] ?? '').toString();
                                      final String dataScadenza = (item['scadenza'] ?? '').toString();
                                      final int giorniRimasti = _giorniAllaScadenza(dataScadenza);

                                      Color coloreStato = const Color(0xFF10B981);
                                      String testoScadenza = 'Scade tra $giorniRimasti gg ($dataScadenza)';
                                      if (giorniRimasti < 0) {
                                        coloreStato = const Color(0xFFEF4444);
                                        testoScadenza = 'SCADUTO il $dataScadenza';
                                      } else if (giorniRimasti <= 3) {
                                        coloreStato = const Color(0xFFF59E0B);
                                        testoScadenza = giorniRimasti == 0
                                            ? 'Scade OGGI ($dataScadenza)'
                                            : 'Scade tra $giorniRimasti gg ($dataScadenza)';
                                      }

                                      return Container(
                                        padding: const EdgeInsets.all(14),
                                        decoration: BoxDecoration(
                                          color: Colors.white,
                                          borderRadius: BorderRadius.circular(16),
                                          border: Border.all(color: const Color(0xFFE2E8F0)),
                                        ),
                                        child: Wrap(
                                          alignment: WrapAlignment.spaceBetween,
                                          crossAxisAlignment: WrapCrossAlignment.center,
                                          spacing: 12,
                                          runSpacing: 10,
                                          children: [
                                            Row(
                                              mainAxisSize: MainAxisSize.min,
                                              children: [
                                                Container(
                                                  width: 44,
                                                  height: 44,
                                                  decoration: BoxDecoration(
                                                    color: aperta
                                                        ? const Color(0xFFFEF3C7)
                                                        : const Color(0xFFD1FAE5),
                                                    borderRadius: BorderRadius.circular(12),
                                                  ),
                                                  child: Icon(
                                                    aperta ? Icons.lock_open_rounded : Icons.inventory_2_rounded,
                                                    color: aperta ? const Color(0xFFD97706) : const Color(0xFF059669),
                                                  ),
                                                ),
                                                const SizedBox(width: 12),
                                                Column(
                                                  crossAxisAlignment: CrossAxisAlignment.start,
                                                  children: [
                                                    Wrap(
                                                      crossAxisAlignment: WrapCrossAlignment.center,
                                                      spacing: 8,
                                                      runSpacing: 4,
                                                      children: [
                                                        Text(
                                                          nomeItem,
                                                          style: const TextStyle(
                                                            fontSize: 15,
                                                            fontWeight: FontWeight.w700,
                                                            color: Color(0xFF0F172A),
                                                          ),
                                                        ),
                                                        sfuso
                                                            ? _pillBadge(
                                                                'FRESCO • SFUSO',
                                                                const Color(0xFFECFDF5),
                                                                const Color(0xFF047857),
                                                              )
                                                            : _pillBadge(
                                                                aperta ? 'APERTA • PAO ${item['pao_giorni'] ?? 5}gg' : 'SIGILLATA',
                                                                aperta ? const Color(0xFFFEF3C7) : const Color(0xFFF1F5F9),
                                                                aperta ? const Color(0xFFB45309) : const Color(0xFF475569),
                                                              ),
                                                      ],
                                                    ),
                                                    const SizedBox(height: 5),
                                                    Wrap(
                                                      crossAxisAlignment: WrapCrossAlignment.center,
                                                      spacing: 6,
                                                      children: [
                                                        Text(
                                                          '${item['quantita']}${item['unita']}',
                                                          style: const TextStyle(
                                                            fontWeight: FontWeight.w700,
                                                            color: Color(0xFF334155),
                                                            fontSize: 13,
                                                          ),
                                                        ),
                                                        const Text('•', style: TextStyle(color: Color(0xFF94A3B8))),
                                                        Icon(Icons.schedule, size: 14, color: coloreStato),
                                                        Text(
                                                          testoScadenza,
                                                          style: TextStyle(
                                                            color: coloreStato,
                                                            fontWeight: FontWeight.w600,
                                                            fontSize: 12.5,
                                                          ),
                                                        ),
                                                      ],
                                                    ),
                                                  ],
                                                ),
                                              ],
                                            ),
                                            Row(
                                              mainAxisSize: MainAxisSize.min,
                                              children: [
                                                if (!sfuso && !aperta) ...[
                                                  TextButton.icon(
                                                    onPressed: () => apriConfezione(item['id']),
                                                    icon: const Icon(Icons.open_in_new, size: 16),
                                                    label: const Text('Apri'),
                                                    style: TextButton.styleFrom(
                                                      foregroundColor: const Color(0xFFD97706),
                                                      backgroundColor: const Color(0xFFFEF3C7).withValues(alpha: 0.5),
                                                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                                                      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                                                    ),
                                                  ),
                                                  const SizedBox(width: 6),
                                                ],
                                                TextButton.icon(
                                                  onPressed: () => segnaScaduto(item['id']),
                                                  icon: const Icon(Icons.delete_outline, size: 16),
                                                  label: const Text('Spreco'),
                                                  style: TextButton.styleFrom(
                                                    foregroundColor: const Color(0xFFDC2626),
                                                    backgroundColor: const Color(0xFFFEE2E2).withValues(alpha: 0.5),
                                                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                                                    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                                                  ),
                                                ),
                                              ],
                                            ),
                                          ],
                                        ),
                                      );
                                    },
                                  ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _kpiCard(String titolo, String valore, IconData icona, Color colore) {
    return Expanded(
      child: Container(
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: const Color(0xFFE2E8F0)),
        ),
        child: Row(
          children: [
            Container(
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(
                color: colore.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Icon(icona, color: colore, size: 18),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    valore,
                    style: const TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w800,
                      color: Color(0xFF0F172A),
                    ),
                  ),
                  Text(
                    titolo,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 11, color: Color(0xFF64748B)),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _pillBadge(String testo, Color sfondo, Color testoColore) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(color: sfondo, borderRadius: BorderRadius.circular(6)),
      child: Text(
        testo,
        style: TextStyle(fontSize: 10, fontWeight: FontWeight.w800, color: testoColore, letterSpacing: 0.3),
      ),
    );
  }
}

class _AggiungiAlimentoDialog extends StatefulWidget {
  const _AggiungiAlimentoDialog();

  @override
  State<_AggiungiAlimentoDialog> createState() => _AggiungiAlimentoDialogState();
}

class _AggiungiAlimentoDialogState extends State<_AggiungiAlimentoDialog> {
  final TextEditingController nomeCtrl = TextEditingController();
  final TextEditingController quantitaCtrl = TextEditingController();
  final TextEditingController paoCtrl = TextEditingController(text: '5');
  String unitaScelta = 'g';
  DateTime dataScelta = DateTime.now().add(const Duration(days: 7));
  bool salvataggioInCorso = false;
  String? erroreForm;

  @override
  void dispose() {
    nomeCtrl.dispose();
    quantitaCtrl.dispose();
    paoCtrl.dispose();
    super.dispose();
  }

  Future<void> _salva() async {
    final String nome = nomeCtrl.text.trim();
    final String qtaStr = quantitaCtrl.text.trim().replaceAll(',', '.');
    final double? qta = double.tryParse(qtaStr);
    final String paoStr = paoCtrl.text.trim();
    final int? pao = paoStr.isEmpty ? 5 : int.tryParse(paoStr);

    if (nome.isEmpty) {
      setState(() => erroreForm = 'Inserisci il nome del prodotto.');
      return;
    }
    if (qta == null || qta <= 0) {
      setState(() => erroreForm = 'Inserisci una quantità valida maggiore di 0.');
      return;
    }
    if (pao == null || pao < 1 || pao > 365) {
      setState(() => erroreForm = 'Il PAO deve essere un numero intero tra 1 e 365 giorni.');
      return;
    }

    final dataFormattata =
        '${dataScelta.year}-${dataScelta.month.toString().padLeft(2, '0')}-${dataScelta.day.toString().padLeft(2, '0')}';

    setState(() {
      salvataggioInCorso = true;
      erroreForm = null;
    });

    try {
      final url = Uri.parse('http://127.0.0.1:8000/dispensa');
      final res = await http.post(
        url,
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'nome': nome,
          'quantita': qta,
          'unita': unitaScelta,
          'scadenza': dataFormattata,
          'pao_giorni': pao,
        }),
      );
      if (!mounted) return;
      if (res.statusCode == 200 || res.statusCode == 201) {
        Navigator.pop(context, true);
      } else {
        String dettaglio = 'Errore backend (${res.statusCode})';
        try {
          final decoded = jsonDecode(res.body);
          if (decoded is Map && decoded['detail'] != null) {
            dettaglio = decoded['detail'].toString();
          }
        } catch (_) {}
        setState(() {
          erroreForm = dettaglio;
          salvataggioInCorso = false;
        });
      }
    } catch (_) {
      if (!mounted) return;
      setState(() {
        erroreForm = 'Errore di connessione al server Python.';
        salvataggioInCorso = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final dataFormattata =
        '${dataScelta.year}-${dataScelta.month.toString().padLeft(2, '0')}-${dataScelta.day.toString().padLeft(2, '0')}';

    return AlertDialog(
      backgroundColor: Colors.white,
      surfaceTintColor: Colors.white,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
      title: const Row(
        children: [
          Icon(Icons.add_circle, color: Color(0xFF10B981)),
          SizedBox(width: 10),
          Expanded(
            child: Text(
              'Aggiungi alla Dispensa',
              style: TextStyle(fontWeight: FontWeight.bold, fontSize: 18),
            ),
          ),
        ],
      ),
      content: SizedBox(
        width: 420,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              TextField(
                controller: nomeCtrl,
                decoration: InputDecoration(
                  labelText: 'Nome prodotto (es. Petto di Pollo)',
                  filled: true,
                  fillColor: const Color(0xFFF8FAFC),
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(12),
                    borderSide: const BorderSide(color: Color(0xFFE2E8F0)),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    flex: 2,
                    child: TextField(
                      controller: quantitaCtrl,
                      keyboardType: const TextInputType.numberWithOptions(decimal: true),
                      decoration: InputDecoration(
                        labelText: 'Quantità',
                        filled: true,
                        fillColor: const Color(0xFFF8FAFC),
                        border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
                      ),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: DropdownButtonFormField<String>(
                      initialValue: unitaScelta,
                      decoration: InputDecoration(
                        labelText: 'Unità',
                        filled: true,
                        fillColor: const Color(0xFFF8FAFC),
                        border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
                      ),
                      items: ['g', 'ml', 'pz']
                          .map((u) => DropdownMenuItem(value: u, child: Text(u)))
                          .toList(),
                      onChanged: salvataggioInCorso
                          ? null
                          : (val) {
                              if (val != null) setState(() => unitaScelta = val);
                            },
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    flex: 2,
                    child: InkWell(
                      onTap: salvataggioInCorso
                          ? null
                          : () async {
                              final picked = await showDatePicker(
                                context: context,
                                initialDate: dataScelta,
                                firstDate: DateTime.now().subtract(const Duration(days: 30)),
                                lastDate: DateTime.now().add(const Duration(days: 1825)),
                              );
                              if (picked != null && mounted) {
                                setState(() => dataScelta = picked);
                              }
                            },
                      child: InputDecorator(
                        decoration: InputDecoration(
                          labelText: 'Data di scadenza',
                          prefixIcon: const Icon(Icons.calendar_month, size: 20),
                          filled: true,
                          fillColor: const Color(0xFFF8FAFC),
                          border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
                        ),
                        child: Text(
                          dataFormattata,
                          style: const TextStyle(fontWeight: FontWeight.w600),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: TextField(
                      controller: paoCtrl,
                      keyboardType: TextInputType.number,
                      decoration: InputDecoration(
                        labelText: 'PAO (gg)',
                        filled: true,
                        fillColor: const Color(0xFFF8FAFC),
                        border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
                      ),
                    ),
                  ),
                ],
              ),
              if (erroreForm != null) ...[
                const SizedBox(height: 12),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: const Color(0xFFFEF2F2),
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(color: const Color(0xFFFECACA)),
                  ),
                  child: Text(
                    erroreForm!,
                    style: const TextStyle(fontSize: 12.5, color: Color(0xFF991B1B), fontWeight: FontWeight.w600),
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
      actionsPadding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
      actions: [
        TextButton(
          onPressed: salvataggioInCorso ? null : () => Navigator.pop(context, false),
          child: const Text('Annulla', style: TextStyle(color: Color(0xFF64748B))),
        ),
        FilledButton(
          style: FilledButton.styleFrom(
            backgroundColor: const Color(0xFF10B981),
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
            padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 12),
          ),
          onPressed: salvataggioInCorso ? null : _salva,
          child: Text(
            salvataggioInCorso ? 'Salvataggio...' : 'Salva Prodotto',
            style: const TextStyle(fontWeight: FontWeight.bold),
          ),
        ),
      ],
    );
  }
}