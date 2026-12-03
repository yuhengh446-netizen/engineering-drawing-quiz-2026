#include <Windows.h>
#include <opencv2/opencv.hpp>
#include <iostream>
#include <vector>
#include <string>
#include "library.hpp"
#include <chrono>
#include <filesystem>

using namespace cv;
using namespace std;
using namespace chrono;

int threshold1 = 500;
int threshold2 = 100;
int w = 2180, h = 1560; //A3图纸的10倍
string input_path = "C:/Users/Dell/Desktop/测试/TEST/3-5/test (21).jpg";
#pragma region Test Input Paths
// string input_path_formwork = "C:/Users/Dell/Desktop/4-20.jpg";			   //C:/Users/Dell/Desktop/3-6.jpg
// string input_path_small = "C:/Users/Dell/Desktop/4-20test/2/test (3).jpg"; //C:/Users/Dell/Desktop/3-6test/2/test (3).jpg
#pragma endregion
int Topic_mode = 1; //0表示一整张，1表示一个小题
#pragma region Test Input Parameters
// int Topic_num = 3;		 // 题目数量——2、4或3，3表示标题栏在左侧的模板（即模板有两个题目但是旋转了90°）
// int View_num = 3;		 // 视图数量,无立体图为3，有立体图为4（这个参数主要是在分割模板视图时起作用）
// int Topic_index_new = 1; //选择小题的题号，0-3
#pragma endregion

int main(int argc, char *argv[]) //int argc, char *argv[]
{
	// auto start = high_resolution_clock::now(); // 记录开始时间
	if (argc != 5) //原来是5，为了调试改成4，一会记得改回去
	{
		cout << "错误！请按照要求输入正确的文件" << endl;
		return -1;
	}

	string input_Topic_ID = argv[1];		//程序输入的第二个参数，题目编号，如3-7
	int input_Topic_Sub_ID = atoi(argv[2]); //程序输入的第三个参数，小题编号，1\2\3\4
	string directory_path = argv[3];		//程序输入的第四个参数，路径配置文件，Directory.ini//C:/Users/Dell/Desktop/code/TEST11.18/Directory.ini
	string input_path_small = argv[4];		//小题图像文件路径//这行是不注释掉的，一般调试时会注释掉，改完代码记得改回去

	string config_Path = std::filesystem::current_path().string() + "/config.ini"; //当前文件夹下的config.ini文件
	//cout << "config_Path: " << config_Path << endl;
	if (!std::filesystem::exists(config_Path) || !std::filesystem::exists(directory_path))
	{
		cout << "错误！未找到config.ini或Directory.ini文件" << endl;
		return -1;
	}

	string formwork_path = ReadIniString(directory_path, "Template Directory", "tempDir", ""); //模板文件夹路径
	string save_path = ReadIniString(directory_path, "Save Directory", "saveDir", "");		   //保存文件夹路径
	//string input_path_small = ReadIniString(directory_path, "Sample Directory", "sampleDir", ""); //小题图像文件路径
	//上面这行是注释掉的，一般调试时会取消注释，改完代码记得改回去

	int Topic_num = stoi(ReadIniString(config_Path, "Topic Num", input_Topic_ID, "0")); //题目数量
	int View_num = stoi(ReadIniString(config_Path, "View Num", input_Topic_ID, "0"));	//视图数量
	int Topic_index_new = input_Topic_Sub_ID - 1;										//选择小题的索引，0、1、2、3

	size_t last_slash_pos = input_path_small.find_last_of("/\\");
	size_t last_dot_pos = input_path_small.find_last_of(".");
	string filename = input_path_small.substr(last_slash_pos + 1, last_dot_pos - last_slash_pos - 1); // 小题图像的名称

	string input_path_formwork = formwork_path + "/" + input_Topic_ID + "/" + input_Topic_ID + ".jpg";	//模板图像绝对路径
	string output_path_sample = save_path + "/" + input_Topic_ID + "_" + filename + "_result" + ".jpg"; //保存小题结果的文件夹路径

	// cout << filename << endl;
	// cout << "保存路径为：" << output_path_sample << endl;
	// cout << "模板路径为：" << input_path_formwork << endl;
	// cout << "Topic_num: " << Topic_num << ", View_num: " << View_num << ", Topic_index_new: " << Topic_index_new << endl;

	//创建一个ini文件，名称为input_Topic_ID + "_" + filename+".ini"，用于保存该小题的批改结果
	string result_ini_path = save_path + "/" + input_Topic_ID + "_" + filename + "_result" + ".ini";

	switch (Topic_mode)
	{
	case 0: //case 0表示整张作业图批阅的模式，可以不用看（现在采用的是单个题目批改的模式，即case 1）
	{
		// 找到最后一个斜杠的位置
		size_t last_slash_pos = input_path.find_last_of("/\\");
		// 找到最后一个点的位置（扩展名前的点）
		size_t last_dot_pos = input_path.find_last_of(".");
		// 提取文件名（不带扩展名）
		string filename = input_path.substr(last_slash_pos + 1, last_dot_pos - last_slash_pos - 1);
		cout << filename << endl;

		imgprocess sample, formwork; //样本，模板
		formwork.Ori = imread(input_path_formwork);
		sample.Ori = imread(input_path);
		if (sample.Ori.empty() || formwork.Ori.empty())
		{
			printf("could not load...\n");
			return -1;
		}

		preprocessImage(sample, threshold1, threshold2);
		preprocessImage(formwork, threshold1, threshold2);
		vector<Point> Corners, NewCorners;				   //样本最大框角点(无序)，样本最大框角点(有序，逆时针)
		vector<Point> formworkCorners, formworkNewCorners; //模板最大框角点(无序)，模板最大框角点(有序，逆时针)
		Corners = getcountours(sample);
		NewCorners = reorder(Corners);
		getwarp(sample, NewCorners, Topic_num, w, h); //透视变换，sample.Warp为样本变换后的图像
		formworkCorners = getcountours(formwork);
		formworkNewCorners = reorder(formworkCorners);
		getwarp(formwork, formworkNewCorners, Topic_num, w, h); //透视变换，formwork.Warp为模板变换后的图像

		WholeImage sampleWhole, formworkWhole;	//样本所有小题，模板所有小题
		Divide(sample, sampleWhole, Topic_num); //分割样本小题图像

		//Classify_Views(sampleWhole, View_num, 1); //分类样本小题图像视图

		Divide_Formwork(formwork, formworkWhole, Topic_num); //分割模板小题图像
		//Classify_Views(formworkWhole, View_num, 0);          //分类模板小题图像视图

		vector<Point> flag1, flag2; // 用于存储分类结果的标志点
		for (int i = 0; i < sampleWhole.small_Image.size(); i++)
		{
			Mat src = sampleWhole.small_Image[i].originalImage.clone();
			Classify_Views(formworkWhole, i, View_num, flag1, flag2);
			int mid = flag2[i].x - (flag2[i].x - flag1[i].x) / 3;
			line(src, Point(mid, 0), Point(mid, flag1[i].y + 30), Scalar(0, 255, 0), 2);
			line(src, Point(0, flag1[i].y + 30), Point(src.cols, flag1[i].y + 30), Scalar(0, 255, 0), 2);
			rectangle(src, Point(mid + 20, flag1[i].y + 30), Point(src.cols, src.rows), Scalar(0, 0, 255), -1);

			Mat img_Main = src(Rect(Point(0, 0), Point(mid, flag1[i].y + 30)));
			Mat img_Left = src(Rect(Point(mid, 0), Point(src.cols, flag1[i].y + 30)));
			Mat img_Top = src(Rect(Point(0, flag1[i].y + 30), Point(mid + 20, src.rows)));

			Mat temp_Main = formworkWhole.small_Image[i].Main.clone();
			Mat temp_Top = formworkWhole.small_Image[i].Top.clone();
			Mat temp_Left = formworkWhole.small_Image[i].Left.clone();
			// imshow("img_Main", img_Main);
			// imshow("img_Left", img_Left);
			// imshow("img_Top", img_Top);
			// waitKey(0);

#pragma region Matching and Stitching Section
			Mat croppedImg_Main = Match_cut(img_Main, temp_Main, 1);
			Mat croppedImg_Left = Match_cut(img_Left, temp_Left, 1);
			Mat croppedImg_Top = Match_cut(img_Top, temp_Top, 1);

			// Mat croppedImg_Main_inv, croppedImg_Left_inv, croppedImg_Top_inv;
			// bitwise_not(croppedImg_Main, croppedImg_Main_inv);
			// bitwise_not(croppedImg_Left, croppedImg_Left_inv);
			// bitwise_not(croppedImg_Top, croppedImg_Top_inv);

			Mat croppedImg_Main_clean = Remove_AuxiliaryLines(croppedImg_Main);
			Mat croppedImg_Left_clean = Remove_AuxiliaryLines(croppedImg_Left);
			Mat croppedImg_Top_clean = Remove_AuxiliaryLines(croppedImg_Top);
			// Mat croppedImg_Main2 = Match_cut(croppedImg_Main_clean, temp_Main, 1);
#pragma region result match display
			vector<vector<Mat>> imgArray_Main = {{croppedImg_Main, temp_Main, croppedImg_Main_clean}};
			vector<vector<Mat>> imgArray_Left = {{croppedImg_Left, temp_Left, croppedImg_Left_clean}};
			vector<vector<Mat>> imgArray_Top = {{croppedImg_Top, temp_Top, croppedImg_Top_clean}};
			Mat imgstacked_Main = stackImages(imgArray_Main, 0.5);
			Mat imgstacked_Left = stackImages(imgArray_Left, 0.5);
			Mat imgstacked_Top = stackImages(imgArray_Top, 0.5);
			imshow("imgstacked_Main", imgstacked_Main);
			imshow("imgstacked_Left", imgstacked_Left);
			imshow("imgstacked_Top", imgstacked_Top);
#pragma endregion
			vector<vector<Point>> contours_Main, contours_Left, contours_Top;
			Subtract_Excess(temp_Main, croppedImg_Main_clean, contours_Main);
			//imshow("Cropped Result Main", croppedImg_Main_clean);
			// imshow("Cropped Result Left", croppedImg_Left);
			// imshow("Cropped Result Top", croppedImg_Top);
			//imshow("Cropped Result Main2", croppedImg_Main2);

			waitKey(0);
#pragma endregion
		}
		//waitKey(0);
		destroyAllWindows(); // 销毁所有窗口
							 // auto end = high_resolution_clock::now();                                    // 记录结束时间
							 // auto duration = duration_cast<milliseconds>(end - start);                   // 计算时间差
							 // cout << "Processing time: " << duration.count() << " milliseconds" << endl; // 输出处理时间

		break;
	}

	case 1:
	{

		imgprocess formwork; //样本，模板
		Topic sample_new;
		formwork.Ori = imread(input_path_formwork);
		sample_new.originalImage = imread(input_path_small);
		if (sample_new.originalImage.empty() || formwork.Ori.empty())
		{
			printf("could not load...\n");
			return -1;
		}

		preprocessImage(formwork, threshold1, threshold2);
		vector<Point> formworkCorners, formworkNewCorners; //模板最大框角点(无序)，模板最大框角点(有序，逆时针)
		formworkCorners = getcountours(formwork);
		formworkNewCorners = reorder(formworkCorners);
		getwarp(formwork, formworkNewCorners, Topic_num, w, h); //透视变换，formwork.Warp为模板变换后的图像
#pragma region Debugging
		// namedWindow("Formwork Warp", WINDOW_NORMAL | WINDOW_KEEPRATIO);
		// imshow("Formwork Warp", formwork.Warp);
		// waitKey(0);
#pragma endregion

		WholeImage formworkWhole;									  //模板所有小题
		Divide_Wrap_Formwork_new(formwork, formworkWhole, Topic_num); //分割模板小题图像

		/*------------------------------------------------------以上代码用来处理模板图像和接受原始样本，处理模板98%不会出问题------------------------------------------------------------------------*/
		if (!isScannedDocument(sample_new.originalImage))
		{
			cout << "批改出错！输入图像非扫描件" << endl;
			return -1;
		} //2025-11-28 DMY新增扫描件判断

		if ((!Wrap_Sample_new(sample_new, Topic_num)) || (sample_new.Warp_new.empty())) //找到样本小题的四个角点并矫正
		{
			// cout << "边框线不完整或边框线距图像边界太远" << endl;
			//cout << "错误!边框线不完整、边框线距图像边界太远、标题栏没有裁剪" << endl; //2025-11-28 DMY修改提示信息
			//2025-11-30 DMY注释掉11-28修改的提示信息，改为在Wrap_Sample_new函数内输出更具体的错误信息
			return -1;
		} //2025-11-28 DMY新增小题矫正判断，修改了Wrap_Sample_new函数（原来没有返回值）

		getSample_Views(sample_new, formworkWhole, Topic_index_new, View_num); //初步简单分割样本小题各视图,这个函数里面也完成了模板各个视图的精确分割

		Mat temp_Main = formworkWhole.small_Image[Topic_index_new].Main.clone();
		Mat temp_Top = formworkWhole.small_Image[Topic_index_new].Top.clone();
		Mat temp_Left = formworkWhole.small_Image[Topic_index_new].Left.clone();
		// imshow("temp_Main", temp_Main);
		// imshow("temp_Left", temp_Left);
		// imshow("temp_Top", temp_Top);

		Mat result_Main, result_Left, result_Top;
		int tempMain_blue_area, tempLeft_blue_area, tempTop_blue_area;
		int sampleMain_evaluate_Area, sampleLeft_evaluate_Area, sampleTop_evaluate_Area;
		int error_code; //2026-1-27 DMY新增error_code参数，用于错误标记

		result_Main = get_correct_result(sample_new.Main, temp_Main, sampleMain_evaluate_Area, tempMain_blue_area);
		if (result_Main.empty())
		{
			WriteIniString(result_ini_path, "Score", "points", "-1");
			return -1;
		}

		result_Left = get_correct_result(sample_new.Left, temp_Left, sampleLeft_evaluate_Area, tempLeft_blue_area);
		if (result_Left.empty())
		{
			WriteIniString(result_ini_path, "Score", "points", "-1");
			return -1;
		}

		result_Top = get_correct_result(sample_new.Top, temp_Top, sampleTop_evaluate_Area, tempTop_blue_area);
		if (result_Top.empty())
		{
			WriteIniString(result_ini_path, "Score", "points", "-1");
			return -1;
		} //2025-11-28/1-27 DMY新增样本视图矫正失败判断/由原来if (result_Main.empty() || result_Left.empty() || result_Top.empty())一起判断改为单个判断，这样更好定位是哪个视图出错，且方便标记

		if ((tempMain_blue_area + tempLeft_blue_area + tempTop_blue_area) <= 0)
		{
			// cout << "错误！模板图像没有蓝色答案部分" << endl;
			cout << "批改出错！错误代码：4" << endl; //2025-12-8 2025-12-8 DMY修改，统一错误提示格式
			return -1;
		}
		Mat canvas = concat(result_Main, result_Left, result_Top, 20);

		double sample_total_evaluate_Area = sampleMain_evaluate_Area + sampleLeft_evaluate_Area + sampleTop_evaluate_Area;
		double temp_total_blue_area = tempMain_blue_area + tempLeft_blue_area + tempTop_blue_area;
		double score = sample_total_evaluate_Area / temp_total_blue_area;

		//2025-11-28 DMY评级参数有所改变
		if (score <= 0.15)
		{
			//putText(canvas, "A", Point(canvas.cols - 100, canvas.rows - 100), 2, 5, Scalar(0, 0, 255), 5);//2025-12-9 DMY注释掉该行，不在图像上标记评级的代码
			cout << "批改完成！此题的分数为：95" << endl;
			WriteIniString(result_ini_path, "Score", "points", "95");
		}
		else if (score <= 0.35)
		{
			//putText(canvas, "B", Point(canvas.cols - 100, canvas.rows - 100), 2, 5, Scalar(0, 0, 255), 5);//2025-12-9 DMY注释掉该行，不在图像上标记评级的代码
			cout << "批改完成！此题分数为：85" << endl;
			WriteIniString(result_ini_path, "Score", "points", "85");
		}
		else if (score <= 0.65)
		{
			//putText(canvas, "C", Point(canvas.cols - 100, canvas.rows - 100), 2, 5, Scalar(0, 0, 255), 5);//2025-12-9 DMY注释掉该行，不在图像上标记评级的代码
			cout << "批改完成！此题分数为：75" << endl;
			WriteIniString(result_ini_path, "Score", "points", "75");
		}
		else
		{
			//putText(canvas, "D", Point(canvas.cols - 100, canvas.rows - 100), 2, 5, Scalar(0, 0, 255), 5);//2025-12-9 DMY注释掉该行，不在图像上标记评级的代码------------------------------------------------
			cout << "批改完成！此题分数为：65" << endl;
			WriteIniString(result_ini_path, "Score", "points", "65");
		}
		// namedWindow("result_Main", WINDOW_NORMAL | WINDOW_KEEPRATIO);
		// imshow("result_Main", result_Main);
		// imshow("result_Left", result_Left);
		// imshow("result_Top", result_Top);

		//保存结果
		imwrite(output_path_sample, canvas);
		// 显示结果
		// imshow("canvas", canvas);
		// waitKey(0);
		destroyAllWindows(); // 销毁所有窗口
	}
	default:
		break;
	}
	// auto end = high_resolution_clock::now();					 // 记录结束时间
	// auto duration = duration_cast<milliseconds>(end - start);	 // 计算时间差
	// cout << "处理时间：" << duration.count() << " 毫秒" << endl; // 输出处理时间
	return 0;
}