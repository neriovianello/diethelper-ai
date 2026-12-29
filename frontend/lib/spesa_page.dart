import 'dart:convert';
import 'package:material_ui/material_ui.dart';
import 'package:http/http.dart' as http;

class SpesaPage extends StatefulWidget {
  const SpesaPage({super.key});

  @override
  SpesaPageState createState() => SpesaPageState();
}

class SpesaPageState extends State<SpesaPage> {
  List articoli = [];
  int numPersone = 1;
  bool caricamento = true;
  bool invioInCorso = false;
  String? erroreCaricamento;
  final Set<String> articoliSpuntati = {};

  @override
  void initState() {
    super.initState();
    caricaListaSpesa();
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

  Future<void> caricaListaSpesa() async {
    setState(() {
      caricamento = true;
      erroreCaricamento = null;
    });
    try {
      final res = await http.get(Uri.parse('http://127.0.0.1:8000/spesa'));
      if (!mounted) return;
      if (res.statusCode == 200) {
        final dati = jsonDecode(res.body);
        final List lista = dati['lista_spesa'] ?? [];
        setState(() {
          articoli = lista;
          numPersone = dati['num_persone'] ?? 1;
          articoliSpuntati.clear();
          caricamento = false;
        });
      } else {
        final dettaglio = _estraiDettaglioErrore(res, 'Errore backend (${res.statusCode})');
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

  Future<void> completaSpesa() async {
    final Set<String> inviati = Set<String>.from(articoliSpuntati);
    final selezionati = articoli
        .where((a) => inviati.contains(a['ingrediente'].toString()))
        .map((a) => {
              'ingrediente': a['ingrediente'],
              'quantita_da_acquistare': a['quantita_da_acquistare'],
              'unita': a['unita'],
            })
        .toList();

    if (selezionati.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Seleziona almeno un articolo da caricare in dispensa.')),
      );
      return;
    }

    final int numeroCaricati = selezionati.length;
    setState(() => invioInCorso = true);
    try {
      final res = await http.post(
        Uri.parse('http://127.0.0.1:8000/spesa/completa'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'articoli': selezionati}),
      );

      if (!mounted) return;
      setState(() => invioInCorso = false);

      if (res.statusCode == 200) {
        final int rimasti = articoli.length - numeroCaricati;
        setState(() {
          articoli = articoli
              .where((a) => !inviati.contains(a['ingrediente'].toString()))
              .toList();
          articoliSpuntati.removeAll(inviati);
        });
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              rimasti > 0
                  ? '$numeroCaricati prodotti caricati in Dispensa! Ne restano $rimasti nella lista.'
                  : 'Tutti i $numeroCaricati prodotti caricati nella Dispensa!',
            ),
            backgroundColor: const Color(0xFF10B981),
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
      setState(() => invioInCorso = false);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Errore di connessione al server Python.'),
          backgroundColor: Color(0xFFEF4444),
        ),
      );
    }
  }

  String _capitalizza(String testo) {
    if (testo.isEmpty) return testo;
    return testo[0].toUpperCase() + testo.substring(1);
  }

  @override
  Widget build(BuildContext context) {
    final int articoliConScontoDispensa =
        articoli.where((a) => ((a['quantita_in_dispensa'] ?? 0) as num) > 0).length;

    final bool tuttiSelezionati =
        articoli.isNotEmpty && articoliSpuntati.length == articoli.length;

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
                    runSpacing: 10,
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
                                  color: const Color(0xFF10B981).withValues(alpha:0.15),
                                  borderRadius: BorderRadius.circular(10),
                                ),
                                child: const Icon(Icons.shopping_cart_rounded, color: Color(0xFF10B981), size: 22),
                              ),
                              const SizedBox(width: 10),
                              const Flexible(
                                child: Text(
                                  'Lista Spesa Differenziale',
                                  style: TextStyle(
                                    fontSize: 21,
                                    fontWeight: FontWeight.w800,
                                    color: Color(0xFF0F172A),
                                    letterSpacing: -0.5,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 4),
                          Text(
                            'Per $numPersone ${numPersone == 1 ? 'persona' : 'persone'} • Giacenze dispensa già sottratte',
                            style: const TextStyle(color: Color(0xFF64748B), fontSize: 12.5),
                          ),
                        ],
                      ),
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          IconButton(
                            tooltip: 'Aggiorna lista',
                            onPressed: (caricamento || invioInCorso) ? null : caricaListaSpesa,
                            icon: const Icon(Icons.refresh_rounded, color: Color(0xFF475569)),
                          ),
                          OutlinedButton.icon(
                            onPressed: (caricamento || invioInCorso || articoli.isEmpty)
                                ? null
                                : () {
                                    setState(() {
                                      if (tuttiSelezionati) {
                                        articoliSpuntati.clear();
                                      } else {
                                        articoliSpuntati
                                          ..clear()
                                          ..addAll(articoli.map((e) => e['ingrediente'].toString()));
                                      }
                                    });
                                  },
                            icon: Icon(
                              tuttiSelezionati ? Icons.deselect_rounded : Icons.select_all_rounded,
                              size: 18,
                            ),
                            label: Text(
                              tuttiSelezionati ? 'Deseleziona tutti' : 'Seleziona tutti',
                              style: const TextStyle(fontWeight: FontWeight.bold),
                            ),
                            style: OutlinedButton.styleFrom(
                              foregroundColor: const Color(0xFF0F172A),
                              side: const BorderSide(color: Color(0xFFCBD5E1)),
                              backgroundColor: Colors.white,
                              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
                              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                            ),
                          ),
                          FilledButton.icon(
                            onPressed: (caricamento || invioInCorso || articoliSpuntati.isEmpty)
                                ? null
                                : completaSpesa,
                            icon: const Icon(Icons.add_shopping_cart, size: 18),
                            label: Text(
                              invioInCorso ? 'Salvataggio...' : 'Carica (${articoliSpuntati.length})',
                              style: const TextStyle(fontWeight: FontWeight.bold),
                            ),
                            style: FilledButton.styleFrom(
                              backgroundColor: const Color(0xFF10B981),
                              foregroundColor: Colors.white,
                              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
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
                      _kpiSpesa(
                        'Articoli da Comprare',
                        '${articoli.length}',
                        Icons.receipt_long_outlined,
                        const Color(0xFF0EA5E9),
                      ),
                      const SizedBox(width: 10),
                      _kpiSpesa(
                        'Già Ridotti da Dispensa',
                        '$articoliConScontoDispensa',
                        Icons.savings_outlined,
                        const Color(0xFF10B981),
                      ),
                    ],
                  ),

                  const SizedBox(height: 16),

                  Expanded(
                    child: caricamento
                        ? const Center(child: CircularProgressIndicator())
                        : (erroreCaricamento != null && articoli.isEmpty)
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
                                      onPressed: caricaListaSpesa,
                                      icon: const Icon(Icons.refresh_rounded, size: 18),
                                      label: const Text('Riprova'),
                                      style: FilledButton.styleFrom(
                                        backgroundColor: const Color(0xFF0F172A),
                                      ),
                                    ),
                                  ],
                                ),
                              )
                            : articoli.isEmpty
                                ? const Center(
                                    child: Column(
                                      mainAxisSize: MainAxisSize.min,
                                      children: [
                                        Icon(Icons.check_circle_outline, size: 58, color: Color(0xFF10B981)),
                                        SizedBox(height: 12),
                                        Text(
                                          'Non serve comprare nulla!',
                                          style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold, color: Color(0xFF0F172A)),
                                        ),
                                        SizedBox(height: 4),
                                        Text(
                                          'La tua dispensa copre già tutti gli ingredienti del piano settimanale.',
                                          style: TextStyle(color: Color(0xFF64748B)),
                                          textAlign: TextAlign.center,
                                        ),
                                      ],
                                    ),
                                  )
                                : ListView.separated(
                                    padding: const EdgeInsets.only(bottom: 20),
                                    itemCount: articoli.length,
                                    separatorBuilder: (_, _) => const SizedBox(height: 10),
                                    itemBuilder: (context, index) {
                                      final item = articoli[index];
                                      final String nome = item['ingrediente'].toString();
                                      final bool spuntato = articoliSpuntati.contains(nome);
                                      final double qtaNec = ((item['quantita_necessaria'] ?? 0) as num).toDouble();
                                      final double qtaDisp = ((item['quantita_in_dispensa'] ?? 0) as num).toDouble();
                                      final double qtaManc = ((item['quantita_netta_mancante'] ?? 0) as num).toDouble();
                                      final double qtaBuy = ((item['quantita_da_acquistare'] ?? 0) as num).toDouble();
                                      final double formatoConf = ((item['formato_confezione_minima'] ?? 0) as num).toDouble();
                                      final int numConf = item['numero_confezioni'] ?? 1;
                                      final String unita = item['unita'] ?? 'g';
                                      final double surplus = qtaBuy - qtaManc;

                                      return InkWell(
                                        borderRadius: BorderRadius.circular(16),
                                        onTap: invioInCorso
                                            ? null
                                            : () {
                                                setState(() {
                                                  spuntato ? articoliSpuntati.remove(nome) : articoliSpuntati.add(nome);
                                                });
                                              },
                                        child: Container(
                                          padding: const EdgeInsets.all(14),
                                          decoration: BoxDecoration(
                                            color: Colors.white,
                                            borderRadius: BorderRadius.circular(16),
                                            border: Border.all(
                                              color: spuntato ? const Color(0xFF10B981) : const Color(0xFFE2E8F0),
                                            ),
                                          ),
                                          child: Row(
                                            children: [
                                              Checkbox(
                                                value: spuntato,
                                                activeColor: const Color(0xFF10B981),
                                                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
                                                onChanged: invioInCorso
                                                    ? null
                                                    : (val) {
                                                        setState(() {
                                                          (val ?? false)
                                                              ? articoliSpuntati.add(nome)
                                                              : articoliSpuntati.remove(nome);
                                                        });
                                                      },
                                              ),
                                              const SizedBox(width: 4),
                                              Expanded(
                                                child: Column(
                                                  crossAxisAlignment: CrossAxisAlignment.start,
                                                  children: [
                                                    Text(
                                                      _capitalizza(nome),
                                                      style: const TextStyle(
                                                        fontSize: 15,
                                                        fontWeight: FontWeight.bold,
                                                        color: Color(0xFF0F172A),
                                                      ),
                                                    ),
                                                    const SizedBox(height: 4),
                                                    Wrap(
                                                      spacing: 6,
                                                      runSpacing: 2,
                                                      children: [
                                                        Text(
                                                          'Fabbisogno: ${qtaNec.round()}$unita',
                                                          style: const TextStyle(fontSize: 12, color: Color(0xFF64748B)),
                                                        ),
                                                        if (qtaDisp > 0)
                                                          Text(
                                                            '• Dispensa: -${qtaDisp.round()}$unita',
                                                            style: const TextStyle(
                                                              fontSize: 12,
                                                              fontWeight: FontWeight.bold,
                                                              color: Color(0xFF059669),
                                                            ),
                                                          ),
                                                        if (surplus > 0)
                                                          Text(
                                                            '• Surplus: +${surplus.round()}$unita',
                                                            style: const TextStyle(
                                                              fontSize: 12,
                                                              color: Color(0xFF0284C7),
                                                              fontWeight: FontWeight.w600,
                                                            ),
                                                          ),
                                                      ],
                                                    ),
                                                  ],
                                                ),
                                              ),
                                              const SizedBox(width: 8),
                                              Container(
                                                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
                                                decoration: BoxDecoration(
                                                  color: const Color(0xFF0F172A),
                                                  borderRadius: BorderRadius.circular(10),
                                                ),
                                                child: Column(
                                                  crossAxisAlignment: CrossAxisAlignment.end,
                                                  children: [
                                                    Text(
                                                      '${qtaBuy.round()} $unita',
                                                      style: const TextStyle(
                                                        color: Colors.white,
                                                        fontWeight: FontWeight.w800,
                                                        fontSize: 13,
                                                      ),
                                                    ),
                                                    Text(
                                                      '$numConf conf. da ${formatoConf.round()}$unita',
                                                      style: const TextStyle(
                                                        color: Color(0xFF94A3B8),
                                                        fontSize: 10,
                                                      ),
                                                    ),
                                                  ],
                                                ),
                                              ),
                                            ],
                                          ),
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

  Widget _kpiSpesa(String titolo, String valore, IconData icona, Color colore) {
    return Expanded(
      child: Container(
        padding: const EdgeInsets.all(12),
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
                color: colore.withValues(alpha:0.12),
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
                    style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: Color(0xFF0F172A)),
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
}