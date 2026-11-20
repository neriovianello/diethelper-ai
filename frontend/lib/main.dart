import 'dart:convert';
import 'package:material_ui/material_ui.dart';
import 'package:http/http.dart' as http;

void main() => runApp(const MaterialApp(home: DispensaPage()));

class DispensaPage extends StatefulWidget {
  const DispensaPage({super.key});
  @override
  State<DispensaPage> createState() => _DispensaPageState();
}

class _DispensaPageState extends State<DispensaPage> {
  List ingredienti = [];

  Future<void> caricaDispensa() async {
    final url = Uri.parse('http://127.0.0.1:8000/dispensa');
    final risposta = await http.get(url);
    if (risposta.statusCode == 200) {
      setState(() {
        ingredienti = jsonDecode(risposta.body);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('DietHelper AI - Dispensa')),
      body: ListView.builder(
        itemCount: ingredienti.length,
        itemBuilder: (context, index) {
          final item = ingredienti[index];
          return ListTile(
            title: Text(item['nome']),
            subtitle: Text('Quantità: ${item['quantita']} ${item['unita']} - Scade il: ${item['scadenza']}'),
          );
        },
      ),
      floatingActionButton: FloatingActionButton(
        onPressed: caricaDispensa,
        child: const Icon(Icons.refresh),
      ),
    );
  }
}